"""
ResumeParser class moved here to decouple from parser.py and resolve circular imports.
"""
from typing import Optional
import logging
import asyncio
from .models.resume_schema import ResumeData, PersonalInfo
from .processors.ocr_processor import OCRProcessor
from .processors.markdown_processor import MarkdownProcessor
from .processors.section_classifier_processor import SectionClassifierProcessor
from .fidelity import apply_file_facts, apply_table_rows, check_fidelity
from .image_reading import MAX_DISAGREEMENTS, ImageReader, read_pictures
from .result_builder import is_empty as _is_empty, resume_from_extraction
from .text_extraction import UnreadableFileError, extract_text

# Fewer characters than this is not a resume, whatever the file was.
MIN_TEXT_CHARS = 50
# An answer where more than this share of the values is not in the resume text
# is an answer about some other resume. It is thrown away, not shown.
FABRICATED_SHARE = 0.5


def _is_fabricated(report: dict) -> bool:
    checked = report["checked"]
    # A value the check ran out of room to look for ("searched": False) is
    # not known to be made up, so it does not count towards the share.
    not_there = [entry for entry in report["not_found"] if entry.get("searched") is not False]
    return checked >= 8 and len(not_there) / checked > FABRICATED_SHARE

logger = logging.getLogger(__name__)


class ResumeParser:
    """
    Main resume parser orchestrator.

    1. ``text_extraction.extract_text`` turns the file into text (PDF with
       columns and tables, Word .docx and .doc, RTF, plain text, and scans,
       photos and screenshots through OCR). Where a hosted model that reads
       images is configured, ``image_reading.read_pictures`` has it read the
       pages that are pictures, and OCR becomes the second reader.
    2. ``StructuredExtractor`` asks the LLM provider chain to copy that text
       into ``ExtractionContract``. Its answer is kept as it is.
    3. spaCy/regex extractors run only when the model returned nothing usable.
    4. ``fidelity.check_fidelity`` compares the result with the text and
       records what is changed, invented, misplaced or missing. The words the
       two readers of a scan disagree on are recorded next to it.
    """
    def __init__(self, *args, **kwargs):
        """
        Initialize the resume parser.

        Supports multiple interface styles for backward compatibility:

        - New style: ResumeParser(llm_service=llm_service, verbose=False)
        - Old style: ResumeParser(storage_service=storage_service, llm_service=llm_service)
        """
        self.logger = logging.getLogger(__name__)

        # Extract parameters with backward compatibility
        storage_service = kwargs.get('storage_service', None)  # For old-style compatibility
        llm_service = kwargs.get('llm_service', None)
        self.verbose = kwargs.get('verbose', False)

        # Handle positional arguments for backward compatibility
        # (old signature: ResumeParser(storage_service, llm_service, config_path))
        if args:
            if len(args) >= 2 and llm_service is None:
                llm_service = args[1]
            elif len(args) == 1 and llm_service is None and hasattr(args[0], 'generate_text_async'):
                llm_service = args[0]

        # Get service from registry if not provided
        if llm_service is None:
            from backend.services.service_registry import provide_llm_service
            llm_service = provide_llm_service()
            self.logger.info("Using LLM service from service registry")

        self.llm_service = llm_service

        from .extractors.structured_extractor import StructuredExtractor
        self.structured_extractor = StructuredExtractor(llm_service)
        self.logger.info("Resume parser initialized with StructuredExtractor (provider chain)")
        # Reads scans and photos from the page image when the service has a
        # hosted provider for that; otherwise it reports itself unavailable.
        self.image_reader = ImageReader(llm_service)

        self.processors = [
            OCRProcessor(),
            MarkdownProcessor(),
            SectionClassifierProcessor()
        ]
        # Secondary and tertiary (non-LLM) extractors
        from .extractors.nlp_extractor import NLPExtractor
        from .extractors.regex_extractor import RegexExtractor
        self.extractors = [
            NLPExtractor(),  # spaCy-powered secondary extractor
            RegexExtractor(),  # regex fallback
        ]

    # ------------------------------------------------------------------
    # File -> text
    # ------------------------------------------------------------------
    async def read_resume_text(self, file_path: str) -> str:
        """Extract the text of a resume file, in reading order.

        Kept for older tools and tests that call it directly. Reading runs in a
        worker thread because OCR on a scanned file takes seconds.
        """
        extracted = await asyncio.to_thread(extract_text, file_path)
        return extracted.text

    async def parse_resume(self, file_path: str, strategy: str = 'fast') -> ResumeData:
        """Parse a resume file and return structured data.

        Args:
            file_path: Path to the resume file
            strategy: Parsing strategy (currently not used, kept for backward compatibility)

        Returns:
            ResumeData object containing structured resume information

        Raises:
            UnreadableFileError: the file cannot be turned into text. It is a
                ValueError whose message is safe to show the uploader.
            ValueError: any other failure.
        """
        try:
            self.logger.info("Starting resume parsing")

            # With a hosted image reader, a server without OCR can still read
            # a scan, so a missing OCR engine is not yet a reason to refuse.
            image_reader = self.image_reader if self.image_reader.available() else None
            extracted = await asyncio.to_thread(extract_text, file_path, image_reader is None)
            if image_reader is not None and extracted.picture_pages:
                extracted = await read_pictures(file_path, extracted, image_reader)
            text = extracted.text
            if not text or len(text.strip()) < MIN_TEXT_CHARS:
                raise UnreadableFileError(
                    "No readable text was found in this file. If it is a scan or a "
                    "photo, try a clearer copy."
                )
            self.logger.info(f"Extracted {len(text)} characters ({extracted.method})")

            # ----------------------------------------------------------------
            # Primary: LLM structured extraction via the provider chain
            # ----------------------------------------------------------------
            resume_data: Optional[ResumeData] = None
            people_count: Optional[int] = None
            try:
                llm_result = await self.structured_extractor.extract(text, file_path)
                if llm_result and isinstance(llm_result, dict):
                    resume_data = resume_from_extraction(llm_result, text)
                    people_count = llm_result.get("people_count")
                    # The comparison is CPU work; keep it off the event loop.
                    first_look = await asyncio.to_thread(check_fidelity, resume_data.to_dict(), text)
                    if _is_fabricated(first_look):
                        # Seen with a local model whose context window cut the
                        # resume off: it filled the form with "Tech Corp".
                        self.logger.error("Model answer does not match the resume text; discarding it")
                        resume_data = None
            except Exception as llm_exc:
                self.logger.error(f"LLM structured extraction failed: {llm_exc}")
                resume_data = None

            # ----------------------------------------------------------------
            # Backup extractors, only when the model produced nothing usable.
            # A short work history is not a failure: one-job resumes and
            # students with no jobs are real, and replacing the model's reading
            # of them with the regex reading made them worse.
            # ----------------------------------------------------------------
            source = "ai"
            if resume_data is None or _is_empty(resume_data):
                self.logger.info("Model result missing or empty; running backup extractors")
                resume_data = await self._backup_extraction(text, file_path)
                source = "backup"

            if resume_data is None:
                self.logger.error("All extractors failed. Returning minimal ResumeData.")
                resume_data = ResumeData(
                    personal_info=PersonalInfo(name="Extraction Failed"),
                    raw_text=text,
                )
                source = "none"

            self._post_process_resume(resume_data)

            # Compare the result with the text it came from. The report is what
            # lets a person trust the output without rereading the original.
            try:
                report = await asyncio.to_thread(check_fidelity, resume_data.to_dict(), text)
                report["source"] = source
                report["read_method"] = extracted.method
                # How many people's resumes the reader says the file holds
                # (None: it did not say, or the backup readers were used).
                # More than one means the result may mix people, which the
                # comparison above cannot see.
                report["people_count"] = people_count if source == "ai" else None
                report["read_notes"] = list(extracted.notes)
                # Jobs that stand in a table of the file. The check works
                # from the text alone and cannot see a table; the reader of
                # the file can. One entry, or none; and where the reader
                # hands the tables on cell by cell, each such job compared
                # with its own row.
                apply_table_rows(report, resume_data.to_dict(), extracted.tables, extracted.table_cells)
                # What else the file says about its lines: which of them a
                # second reader does not bear out, and which are headings
                # or page furniture by the file's own styles.
                apply_file_facts(report, extracted.unsure_lines, extracted.line_facts, extracted.pages_differ)
                # Who read the pages that are pictures ([] when there are
                # none), and every word two readers disagree on. One reader
                # alone leaves nothing to compare: its misreadings are then
                # invisible to this report, which is what "readers" says.
                report["readers"] = list(extracted.readers)
                report["reading_model"] = extracted.reading_model
                report["reader_disagreements"] = extracted.reader_disagreements[:MAX_DISAGREEMENTS]
                report["reader_disagreement_count"] = len(extracted.reader_disagreements)
                resume_data.fidelity = report
            except Exception as fid_exc:  # the check must never cost the parse
                self.logger.warning(f"Fidelity check failed: {fid_exc}")

            self.logger.info("Successfully parsed resume")
            return resume_data

        except UnreadableFileError:
            raise
        except Exception as e:
            self.logger.error(f"Error parsing resume: {e}")
            raise ValueError(f"Failed to parse resume: {str(e)}")

    async def _backup_extraction(self, text: str, file_path: str) -> Optional[ResumeData]:
        """spaCy, then regex. Returns None when neither finds anything."""
        for extractor in self.extractors:
            try:
                self.logger.info(f"Running extractor: {extractor.name}")
                result = await extractor.extract(text, file_path)
            except Exception as ext_exc:
                self.logger.warning(f"Extractor {extractor.name} failed: {ext_exc}")
                continue
            if not result:
                continue
            try:
                return resume_from_extraction(result, text)
            except Exception as conv_exc:
                self.logger.warning(f"Extractor {extractor.name} result unusable: {conv_exc}")
        return None

    # ------------------------------------------------------------------
    # Post-processing helpers
    # ------------------------------------------------------------------
    def _post_process_resume(self, resume_data: ResumeData) -> None:
        """Type safety and duplicate skills. Nothing here rewrites a value:
        the result should say what the resume says."""
        if not isinstance(resume_data.personal_info, PersonalInfo):
            try:
                if isinstance(resume_data.personal_info, dict):
                    resume_data.personal_info = PersonalInfo(**resume_data.personal_info)
                else:
                    resume_data.personal_info = PersonalInfo(name=str(resume_data.personal_info))
            except Exception as conv_e:
                self.logger.warning(f"Failed to normalise personal_info type: {conv_e}")

        # A skill listed twice is kept once. A skill the resume lists under
        # two of its own headings ("Languages: SQL" and "Databases: SQL") is
        # in both lines of the original, so it is kept under both: dropped
        # from the second, that line no longer says what the resume says.
        seen = set()
        unique_skills = []
        for skill in resume_data.skills or []:
            name = " ".join((skill.name or "").split())
            key = (" ".join((getattr(skill, "group", None) or "").lower().split()), name.lower())
            if name and key not in seen:
                seen.add(key)
                skill.name = name
                unique_skills.append(skill)
        resume_data.skills = unique_skills
