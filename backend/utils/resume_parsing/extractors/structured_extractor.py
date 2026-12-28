import json
import logging
import os
import sys
from typing import Type, Dict, Any, Optional

from pydantic import BaseModel, ValidationError

# Add proper path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../../')))

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.extractors.base_extractor import BaseExtractor
from backend.services.llm_service import LLMService, get_llm_service

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Fields the model must never be asked to produce. `raw_text` is the resume we
# just handed it: regenerating it verbatim roughly doubles output tokens for data
# we already hold locally (resume_parser_main sets raw_text from our own input),
# and it is where generation derails - qwen3:8b falls into a repeated-"\n" loop
# and the response is cut off mid-string. One unterminated string makes the WHOLE
# document unparseable, so a resume whose name/email/phone were extracted
# perfectly still scores 0 on every field. Found by evals 2026-08-27.
MODEL_EXCLUDED_FIELDS = ("raw_text",)

# Output budget for one extraction. Shared with evals/run_eval.py so the eval
# measures the same ceiling production uses - they were 4096 vs 8192 for a while,
# which made a reasoning model look inaccurate when it was merely truncated.
# Note this budget also covers reasoning tokens on models that emit them.
# Raised from 8192: a resume with 280 skills under 23 headings and 190 bullets
# is 11,800 tokens when every skill is an entry of its own, as rule 12 asks.
# Cut off at 8192 that answer was thrown away whole, four times in four.
EXTRACTION_MAX_TOKENS = 16384


def extraction_schema(contract: Optional[Type[BaseModel]] = None) -> Dict[str, Any]:
    """JSON schema for what the LLM should generate: the provider's schema
    constraint. ``ExtractionContract`` lives in contracts/extraction_contract.py."""
    return (contract or ExtractionContract).model_json_schema()


class StructuredExtractor(BaseExtractor):
    """
    An extractor that uses a large language model to extract structured data from a resume.
    It relies on a Pydantic model (contract) to define the desired output schema.
    """

    def __init__(self, llm_service: Optional[LLMService] = None):
        # Uses the provider chain (Ollama -> OpenRouter -> Claude) via LLMService
        if llm_service is None:
            self.llm_service = get_llm_service()
        else:
            self.llm_service = llm_service
        logger.info("StructuredExtractor initialized with LLMService (provider chain)")

    @property
    def name(self) -> str:
        """Return the name of the extractor."""
        return "StructuredExtractor"

    async def extract(self, raw_text: str, file_path: str = "") -> Dict[str, Any]:
        """
        Extracts structured data from the resume text using the specified contract.

        Args:
            raw_text: The raw text of the resume.
            file_path: The path to the original resume file.

        Returns:
            A dictionary with the extracted data, conforming to the contract.
        """
        # The model is asked for ExtractionContract, a purpose-built answer
        # format (contracts/extraction_contract.py). raw_text is never part of
        # it; it is attached downstream from our own input. See
        # MODEL_EXCLUDED_FIELDS.
        contract = ExtractionContract
        logger.info(f"Starting structured extraction using LLM: {type(self.llm_service)} model: {getattr(self.llm_service, 'model', None)}")

        # Generate the schema from the Pydantic model
        schema = extraction_schema()

        # Create the prompt for the LLM
        prompt = self._create_prompt(raw_text, schema)
        
        response_text = ""
        extracted_data: Dict[str, Any] = {}
        try:
            # Call the provider chain with the extraction schema. Providers with
            # native schema support (Ollama format param, Claude messages.parse)
            # enforce conformance server-side; OpenAI-compatible providers get a
            # JSON instruction plus the repair layer in generate_structured.
            if hasattr(self.llm_service, "generate_structured"):
                extracted_data = await self.llm_service.generate_structured(
                    prompt,
                    contract,
                    system_message="You are a resume parsing specialist AI. Extract relevant information accurately.",
                    max_tokens=EXTRACTION_MAX_TOKENS,
                    task_type="resume_parsing",
                )
            else:
                # Fallback for callers injecting a legacy/plain-text service
                response_text = await self.llm_service.generate_text_async(
                    prompt,
                    system_message="You are a resume parsing specialist AI. Extract relevant information accurately.",
                    max_tokens=EXTRACTION_MAX_TOKENS,
                    task_type="resume_parsing",
                )
                extracted_data = self._parse_llm_response(response_text)

            # Validate the data against the contract
            try:
                validated_data = contract.model_validate(extracted_data)
            except Exception as ve:
                logger.warning(f"Validation failed on first attempt: {ve}. Retrying with stricter prompt...")
                strict_prompt = (
                    prompt
                    + "\n\nIMPORTANT: Respond with a single raw JSON object only. Do NOT include code fences, explanations, or extra text."
                )
                response_text = await self.llm_service.generate_text_async(
                    strict_prompt, max_tokens=EXTRACTION_MAX_TOKENS, task_type="resume_parsing"
                )
                extracted_data = self._parse_llm_response(response_text)
                validated_data = contract.model_validate(extracted_data)

            logger.info("Successfully extracted and validated structured data.")
            data = validated_data.model_dump()

            # The model's answer is returned as it is. This used to be followed
            # by about 400 lines of regex "enhancement" that second-guessed it:
            # education years were wiped unless written in parentheses, a
            # military entry was added whenever a regex saw a rank, veterans'
            # bullets containing words like "client" were deleted, and missing
            # fields were filled from an unrelated regex match by position.
            # With a perfect model answer that code still got the result wrong
            # (evals/corpus_results.md, "perfect-model"), so it is gone. What
            # the model missed is reported by the fidelity check, not guessed.
            return data
        
        except json.JSONDecodeError as e:
            logger.error(f"Failed to decode JSON from LLM response: {e}")
            logger.error("LLM response was %d characters (content not logged: it is resume data)", len(response_text or ""))
            return {}
        except ValidationError as e:
            logger.error(f"Validation error for extracted data after retry: {e}")
            logger.error("Extracted data had keys %s (content not logged: it is resume data)", sorted(extracted_data) if isinstance(extracted_data, dict) else type(extracted_data).__name__)
            return {}
        except Exception as e:
            logger.error(f"An unexpected error occurred during structured extraction: {e}", exc_info=True)
            return {}

    def _create_prompt(self, text: str, schema: Dict[str, Any]) -> str:
        """Create a concise prompt for LLM extraction."""
        return create_extraction_prompt(text, schema)

    def _parse_llm_response(self, response_text: str) -> Dict[str, Any]:
        """
        Parses the JSON response from the LLM, robustly cleaning and extracting the main JSON object.
        """
        json_text = None

        
        try:
            # Pre-clean: strip BOM and zero-width characters that can break JSON parsing
            response_text = response_text.replace('\ufeff', '').replace('\u200b', '').replace('\u200c', '').replace('\u200d', '')

            # Method 1: Try to find JSON within markdown code blocks (prefer the longest)
            fenced_blocks = []
            # ```json fenced blocks
            idx = 0
            while True:
                start = response_text.find("```json", idx)
                if start == -1:
                    break
                start_content = start + len("```json")
                end = response_text.find("```", start_content)
                if end == -1:
                    break
                fenced_blocks.append(response_text[start_content:end].strip())
                idx = end + 3
            # Generic ``` fenced blocks
            idx = 0
            while True:
                start = response_text.find("```", idx)
                if start == -1:
                    break
                # Skip json blocks already captured
                if response_text.startswith("```json", start):
                    idx = start + 3
                    continue
                start_content = start + 3
                end = response_text.find("```", start_content)
                if end == -1:
                    break
                fenced_blocks.append(response_text[start_content:end].strip())
                idx = end + 3
            if fenced_blocks:
                # Try the longest fenced block first
                fenced_blocks.sort(key=len, reverse=True)
                for block in fenced_blocks:
                    try:
                        return json.loads(block)
                    except json.JSONDecodeError:
                        # Try trimming to balanced braces within the block
                        brace_count = 0
                        start_pos = -1
                        for i, ch in enumerate(block):
                            if ch == '{':
                                if brace_count == 0:
                                    start_pos = i
                                brace_count += 1
                            elif ch == '}':
                                brace_count -= 1
                                if brace_count == 0 and start_pos != -1:
                                    candidate = block[start_pos:i+1]
                                    try:
                                        return json.loads(candidate)
                                    except Exception:
                                        pass
                # Fall through to next methods if fenced attempts fail

            
            # Method 2: Try to parse the entire response as JSON
            try:
                return json.loads(response_text)
            except json.JSONDecodeError:
                pass
            
            # Method 3: Find the start and end of the main JSON object
            start_brace = response_text.find('{')
            end_brace = response_text.rfind('}')

            if start_brace == -1 or end_brace == -1 or start_brace > end_brace:
                logger.error("Could not find a valid JSON object in the LLM response.")
                raise json.JSONDecodeError("No JSON object found", response_text, 0)

            # Extract the JSON part of the string
            json_text = response_text[start_brace:end_brace + 1]
            
            # Check if JSON is very long and might be truncated
            if len(json_text) > 15000:  # If JSON is very long, it might be truncated
                logger.info(f"Long JSON detected ({len(json_text)} chars), attempting to find complete object by brace counting")
                # Find the last complete JSON object by counting braces
                brace_count = 0
                complete_end = -1
                for i, char in enumerate(json_text):
                    if char == '{':
                        brace_count += 1
                    elif char == '}':
                        brace_count -= 1
                        if brace_count == 0:
                            complete_end = i
                            break
                
                if complete_end > 0:
                    json_text = json_text[:complete_end + 1]
                    logger.info(f"Truncated JSON to complete object at position {complete_end}")
            
            # Method 4: Clean up common JSON issues
            # Remove newlines and carriage returns
            json_text = json_text.replace('\n', ' ').replace('\r', ' ')
            json_text = json_text.replace('\\n', ' ').replace('\\r', ' ')
            
            # Remove any trailing commas before closing braces/brackets
            import re
            # Properly escape the regex pattern to avoid unbalanced parenthesis errors
            json_text = re.sub(r',\s*([}\]])', r'\1', json_text)
            
            # Remove any content after the JSON object by counting braces
            brace_count = 0
            last_complete_pos = 0
            for i, char in enumerate(json_text):
                if char == '{':
                    brace_count += 1
                elif char == '}':
                    brace_count -= 1
                    if brace_count == 0:
                        last_complete_pos = i + 1
                        break
            if last_complete_pos > 0:
                json_text = json_text[:last_complete_pos]

            # Method 4.5: Fix common JSON syntax issues
            # Fix missing commas between array elements
            json_text = re.sub(r'}\s*{', '},{', json_text)  # Fix missing commas between objects
            json_text = re.sub(r']\s*{', '},{', json_text)  # Fix missing commas between array and object
            json_text = re.sub(r'}\s*\[', '},[', json_text)  # Fix missing commas between object and array
            json_text = re.sub(r']\s*\[', '],[', json_text)  # Fix missing commas between arrays
            
            # Fix missing commas after string values before closing braces
            json_text = re.sub(r'"\s*}', '",}', json_text)  # Add missing comma after string before closing brace
            json_text = re.sub(r'"\s*]', '",]', json_text)  # Add missing comma after string before closing bracket
            
            # Fix specific malformed JSON patterns from Nebius AI
            # Fix: "linkedin": "value"} -> "linkedin": "value",}
            json_text = re.sub(r'"linkedin":\s*"([^"]*)"\s*}', r'"linkedin": "\1",}', json_text)
            
            # Fix: "property": "value"} -> "property": "value",} (for other properties)
            json_text = re.sub(r'"([^"]+)":\s*"([^"]*)"\s*}', r'"\1": "\2",}', json_text)
            
            # Fix: "property": "value"} -> "property": "value",} (more specific pattern)
            json_text = re.sub(r'"([^"]+)":\s*"([^"]*)"\s*}\s*$', r'"\1": "\2",}', json_text)
            
            # Fix missing commas after string values before closing braces (more aggressive)
            # But only if there's actually a property after the comma
            json_text = re.sub(r'"([^"]*)"\s*}\s*([^,}\s])', r'"\1",}\2', json_text)
            json_text = re.sub(r'"([^"]*)"\s*]\s*([^,]\s])', r'"\1",]\2', json_text)
            
            # Fix malformed empty arrays - "technologies": ["] -> "technologies": []
            json_text = re.sub(r'"technologies":\s*\["\s*\]', r'"technologies": []', json_text)
            json_text = re.sub(r'"technologies":\s*\["\s*,', r'"technologies": [],', json_text)
            
            # Fix other malformed empty arrays
            json_text = re.sub(r'"([^"]+)":\s*\["\s*\]', r'"\1": []', json_text)
            json_text = re.sub(r'"([^"]+)":\s*\["\s*,', r'"\1": [],', json_text)
            
            # More aggressive fix for malformed arrays with empty strings
            json_text = re.sub(r'\[\s*"\s*\]', '[]', json_text)  # ["] -> []
            json_text = re.sub(r'\[\s*"\s*,', '[],', json_text)  # [", -> [],
            
            # Fix specific patterns that cause JSON parsing errors
            json_text = re.sub(r'"technologies":\s*\["\s*,\s*"', r'"technologies": ["', json_text)
            json_text = re.sub(r'"technologies":\s*\["\s*"', r'"technologies": ["', json_text)
            
            # More aggressive fixes for common JSON malformations
            # Fix missing commas between array elements
            json_text = re.sub(r'\]\s*\[', '],[', json_text)  # ][ -> ],[
            json_text = re.sub(r'}\s*\{', '},{', json_text)  # }{ -> },{
            
            # Fix missing quotes around property names
            json_text = re.sub(r'([{,])\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', json_text)
            
            # Fix common Nebius AI malformations
            json_text = re.sub(r'"([^"]*)"\s*}\s*([^,}\s])', r'"\1",}\2', json_text)
            json_text = re.sub(r'"([^"]*)"\s*]\s*([^,]\s])', r'"\1",]\2', json_text)
            
            # Remove trailing commas that would make JSON invalid
            json_text = re.sub(r',\s*}', '}', json_text)
            json_text = re.sub(r',\s*]', ']', json_text)
            
            # Fix truncated strings by adding closing quotes
            # Look for strings that end abruptly and add closing quote
            json_text = re.sub(r'([^"])\s*([}\]])', r'\1"\2', json_text)
            
            # Attempt to load the extracted JSON
            try:
                return json.loads(json_text)
            except json.JSONDecodeError as parse_error:
                # If still failing, try to fix the specific error
                error_pos = parse_error.pos
                logger.warning(f"JSON parsing failed at position {error_pos}: {parse_error}")
                
                if error_pos < len(json_text):
                    # Try to truncate at a safe position
                    safe_pos = error_pos - 100  # Go back 100 chars to find a safe truncation point
                    if safe_pos > 0:
                        # Find the last complete object or array
                        truncated_text = json_text[:safe_pos]
                        # Find the last complete brace/bracket
                        last_brace = truncated_text.rfind('}')
                        last_bracket = truncated_text.rfind(']')
                        last_pos = max(last_brace, last_bracket)
                        if last_pos > 0:
                            truncated_text = truncated_text[:last_pos + 1]
                            try:
                                logger.info(f"Attempting to parse truncated JSON (length: {len(truncated_text)})")
                                return json.loads(truncated_text)
                            except Exception as e:
                                logger.warning(f"Truncated JSON parsing also failed: {e}")
                
                # If all else fails, try to extract just the basic structure
                try:
                    logger.info("Attempting to extract basic JSON structure as fallback")
                    # Try to find just the personal_info and basic structure
                    basic_json = {
                        "personal_info": {},
                        "experience": [],
                        "education": [],
                        "skills": [],
                        "military": []
                    }
                    
                    # Try to extract personal_info if possible
                    personal_info_match = re.search(r'"personal_info":\s*\{[^}]*\}', json_text)
                    if personal_info_match:
                        try:
                            personal_info_str = "{" + personal_info_match.group(0) + "}"
                            personal_info_data = json.loads(personal_info_str)
                            basic_json["personal_info"] = personal_info_data.get("personal_info", {})
                        except:
                            pass
                    
                    # Try to extract experience entries - more robust pattern
                    # Look for experience array in the JSON
                    experience_array_match = re.search(r'"experience":\s*\[(.*?)\]', json_text, re.DOTALL)
                    if experience_array_match:
                        try:
                            experience_array_text = experience_array_match.group(1)
                            # Split by object boundaries
                            experience_objects = re.findall(r'\{[^}]*\}', experience_array_text)
                            for obj_text in experience_objects[:10]:  # Limit to 10 entries
                                try:
                                    exp_data = json.loads(obj_text)
                                    basic_json["experience"].append(exp_data)
                                except:
                                    # Try to extract individual fields
                                    title_match = re.search(r'"title":\s*"([^"]*)"', obj_text)
                                    company_match = re.search(r'"company":\s*"([^"]*)"', obj_text)
                                    if title_match and company_match:
                                        basic_json["experience"].append({
                                            "title": title_match.group(1),
                                            "company": company_match.group(1),
                                            "responsibilities": []
                                        })
                        except:
                            pass
                    
                    # If no experience array found, try individual experience objects
                    if not basic_json["experience"]:
                        experience_matches = re.findall(r'\{[^}]*"title"[^}]*"company"[^}]*\}', json_text)
                        if experience_matches:
                            try:
                                for match in experience_matches[:10]:  # Limit to 10 entries
                                    exp_data = json.loads(match)
                                    basic_json["experience"].append(exp_data)
                            except:
                                pass
                    
                    # Try to extract education entries - more robust pattern
                    # Look for education array in the JSON
                    education_array_match = re.search(r'"education":\s*\[(.*?)\]', json_text, re.DOTALL)
                    if education_array_match:
                        try:
                            education_array_text = education_array_match.group(1)
                            # Split by object boundaries
                            education_objects = re.findall(r'\{[^}]*\}', education_array_text)
                            for obj_text in education_objects[:5]:  # Limit to 5 entries
                                try:
                                    edu_data = json.loads(obj_text)
                                    basic_json["education"].append(edu_data)
                                except:
                                    # Try to extract individual fields
                                    institution_match = re.search(r'"institution":\s*"([^"]*)"', obj_text)
                                    degree_match = re.search(r'"degree":\s*"([^"]*)"', obj_text)
                                    if institution_match:
                                        basic_json["education"].append({
                                            "institution": institution_match.group(1),
                                            "degree": degree_match.group(1) if degree_match else "",
                                            "field_of_study": "",
                                            "start_date": "",
                                            "end_date": ""
                                        })
                        except:
                            pass
                    
                    # If no education array found, try individual education objects
                    if not basic_json["education"]:
                        education_matches = re.findall(r'\{[^}]*"institution"[^}]*\}', json_text)
                        if education_matches:
                            try:
                                for match in education_matches[:5]:  # Limit to 5 entries
                                    edu_data = json.loads(match)
                                    basic_json["education"].append(edu_data)
                            except:
                                pass
                    
                    # Try to extract skills
                    skills_array_match = re.search(r'"skills":\s*\[(.*?)\]', json_text, re.DOTALL)
                    if skills_array_match:
                        try:
                            skills_array_text = skills_array_match.group(1)
                            # Extract individual skill strings
                            skill_matches = re.findall(r'"([^"]*)"', skills_array_text)
                            basic_json["skills"] = [{"name": skill} for skill in skill_matches if skill.strip()]
                        except:
                            pass
                    
                    return basic_json
                except Exception as e:
                    logger.error(f"All JSON parsing attempts failed: {e}")
                    raise parse_error
            
        except json.JSONDecodeError as e:
            logger.error(f"JSON parsing failed: {e}")
            if json_text:
                logger.error("Could not parse %d characters of model output (content not logged)", len(json_text))
            else:
                logger.error("Could not parse %d characters of model output (content not logged)", len(response_text))
            
            # Method 5: Last resort - try to find and parse the largest JSON object
            try:
                # Use a simpler regex pattern to avoid unbalanced parenthesis errors
                # Look for JSON objects with balanced braces
                brace_count = 0
                start_pos = -1
                json_objects = []
                for i, char in enumerate(response_text):
                    if char == '{':
                        if brace_count == 0:
                            start_pos = i
                        brace_count += 1
                    elif char == '}':
                        brace_count -= 1
                        if brace_count == 0 and start_pos != -1:
                            json_objects.append(response_text[start_pos:i+1])
                
                if json_objects:
                    # Find the longest match (most complete JSON)
                    longest_match = max(json_objects, key=len)
                    return json.loads(longest_match)
                else:
                    raise e
            except Exception:
                raise e


# The answer, sketched. A small local model decoding against a schema whose
# fields are all optional takes the shortest legal path and leaves most of them
# out (no dates, no bullets, no skills); showing it every key fixes that, in a
# twentieth of the space the full JSON schema took.
OUTPUT_SHAPE = """{
  "personal_info": {"name": "...", "email": "...", "phone": "...", "location": "...", "linkedin": "...", "github": null, "website": null, "summary": "..."},
  "experience": [
    {"title": "...", "company": "...", "notes": [], "location": "...", "start_date": "...", "end_date": "...", "responsibilities": ["first bullet as written", "second bullet as written"]}
  ],
  "education": [
    {"institution": "...", "degree": "...", "field_of_study": "...", "start_date": "...", "end_date": "...", "gpa": null, "location": null, "lines": []}
  ],
  "skills": [{"name": "...", "group": null}, {"name": "...", "group": null}],
  "certifications": [{"name": "...", "issuer": "...", "date": "..."}],
  "projects": [{"name": "...", "description": "...", "start_date": null, "end_date": null, "highlights": ["..."]}],
  "languages": [{"name": "...", "proficiency": null}],
  "military": [{"branch": "...", "rank": "...", "clearances": ["..."], "awards": ["..."]}],
  "other_sections": [{"heading": "...", "above_experience": false, "entries": [{"title": null, "organization": null, "location": null, "start_date": null, "end_date": null, "lines": ["..."]}]}],
  "people_count": 1
}"""


def create_extraction_prompt(text: str, schema: Optional[Dict[str, Any]] = None) -> str:
    """The production resume-extraction prompt. Module-level so evals/run_eval.py
    can send exactly what production sends, rather than a copy that drifts.

    ``schema`` is accepted for older callers and is not written into the prompt.
    Every provider already receives the schema on its own channel (Ollama
    ``format``, Claude ``messages.parse``, and the OpenAI-compatible provider
    appends it to the message), so printing it here as well sent 13,000
    characters twice on every paid call and pushed the resume out of a small
    local model's context window.
    """
    prompt = f"""You are transcribing a resume into structured JSON. The resume text is below.

RULES
1. Copy, do not write. Every value must be text that appears in the resume, exactly as it is written there: same words, same spelling, same numbers, same capitalisation. Do not reword, shorten, summarise, translate, correct typos, expand abbreviations or add full stops.
2. Never add anything that is not in the resume. If the resume does not give a value, leave the field empty (null or an empty list). Do not guess a date, an employer, a location, a degree or a skill.
3. Leave nothing out. Every job, every bullet under every job, every school, every certification, every project and every skill listed in the resume must appear in the output, and so must every other section of the resume (rule 14). The summary, profile or objective at the top of the resume is copied whole into "summary": every sentence and every bullet of it, in order, however long, with a line break between bullets. Never shorten it and never keep only its first lines.
4. Bullets: put every bullet or duty line of a job in that job's "responsibilities" list, one entry per bullet, in the order they appear, with the bullet marker removed. A bullet that wraps over several lines is one entry; join its lines with a single space. Do not merge two bullets and do not split one. Any other line that belongs to a job and is not its title, employer, location or dates (for example "Hours per week: 40" or "Supervisor: J. Smith, may contact") also goes in "responsibilities", in its place, as written. Leave "achievements" and "technologies" empty.
5. Jobs: one entry in "experience" for each position. Two positions at the same employer are two entries, each with its own title and dates. When one employer or client line gives dates that cover several positions and each position has dates of its own, every entry takes its own dates, never the dates that cover them all. The line that covers them is not a position: never make an entry of it. What is written under that line and belongs to no one position (a description of the employer, results across the whole period) is still copied: put it, in its place, in the "responsibilities" of the first position listed under the line. "title" is the job title only and "company" is the employer name only; put the city and state in "location". Anything else beside the title or the employer that is no place or date (for example "(Contract)" after a title, "via Example Staffing" after an employer) goes in "notes", one entry each, as written.
6. Dates: copy start and end dates as written (for example "Jun 2021", "06/2021" or "2021"). Do not add a month or a day the resume does not give. When the resume gives one date or one year and not a range, write it once, in "end_date", and leave "start_date" null; never write the same date in both. If a job is current, use the resume's own word for it (for example "Present"); when it gives no end date and no such word, leave "end_date" null.
7. Education: "institution" is the school's full name, "degree" is the qualification as written (for example "Bachelor of Science" or "B.S."), "field_of_study" is the subject, "location" the town written beside the school. A course or certificate that is not a degree (for example "Retail Analytics Professional Certificate") goes whole, in the order written, in "degree", with "field_of_study" null. A school's dates follow rule 6: copy its start and end dates as written into "start_date" and "end_date" (for example "2015" and "2019", or "Sep 2016" and "Jun 2018"). A long school name can wrap onto a second line in a narrow column: when the line under a school is only a campus or city name with no state or country after it (for example "University of Texas" then "Arlington"), it is the end of the school's name, so join the two with a space in "institution". Any other line written directly under a school, before the next school or heading, that is no school, degree or certificate of its own (for example "Thesis: Tidal Flow Models" or "Relevant coursework: Statistics, Finance") goes in that school's "lines", one entry each, as written.
8. Certifications and licences go in the top-level "certifications" list as objects with "name", "issuer" and "date", each copied as written. Leave the "certifications" list inside education entries empty.
9. Projects go in "projects", copied as written. "name" is the whole heading line, including a role or label on it (for example "ShelfWatch - Open Price Tracker Independent Build"), without its dates, which go in "start_date" and "end_date". "description" is the project's paragraph. Its bullets go in "highlights", one each; never run them into the description.
10. Military service: a military job with its own title, dates and duties is an entry in "experience" like any other job, with the branch or unit as "company". Use the "military" list only for service details that are not a job (branch, rank, clearance, awards). Copy a clearance together with the resume's own words about whether or when it is held (for example "held a Secret security clearance during service", "Secret clearance, inactive" or "TS/SCI, current"); do not cut it down to the level alone.
11. The text may come from a PDF with columns or tables, or from a scan. Lines can be wrapped, a sidebar can appear before or after the main text, and table cells, or items set side by side on one line, can be separated by " | ", which is not part of any value. Use the content; ignore the layout.
12. Skills: one entry in "skills" for each skill, copied as written. When the resume puts skills under a label of its own (for example "Languages: Python, Go" or "Operations: Shift Planning | Dock Scheduling"), copy that label, without the colon, into "group" for every skill listed under it. When the resume gives no such label, "group" is null. Never make up a label. Words that open a line of skills and say how well they are known ("Proficient in Python, Go", "Some experience with Excel") are their label ("Proficient in", "Some experience with"); a level after a skill ("Python (advanced)") stays in its "name". Never drop either.
13. Do not put the same text in two fields of one entry. When a value fits two (a rank that is also the job title), use the first and leave the other null.
14. Other sections: any section that is not the summary, work experience, education, skills, certifications, projects, languages or military service (for example key achievements, volunteer work, awards, publications) goes in "other_sections", in the order they appear, with its heading copied into "heading" and "above_experience" true when it comes before the work experience. A plain list is one entry with every bullet or line in "lines"; when a line holds several items side by side, separated by " | " (for example "Shift Planning | Dock Scheduling | Vendor Scorecards"), each item is its own entry in "lines". Items with a role, an organisation or dates of their own (a volunteer post, an award with a year) are one entry each, with "title", "organization", "start_date", "end_date" and their bullets in "lines". A bullet that says again what a job's bullet says is still copied here. Never move a job out of "experience" into here.
15. Last, in "people_count", write how many different people's resumes or profiles this text holds: 1 for an ordinary resume. A referee, a manager or the writer of a recommendation is not a second person, and what they wrote is copied like the rest.
16. Return one JSON object and nothing else.

OUTPUT SHAPE
Use exactly these keys and include every one of them every time. Where the resume has no value, write null for a single value and [] for a list. Repeat the object inside a list once per job, school, certification and so on.
{OUTPUT_SHAPE}

RESUME TEXT
<<<
{text}
>>>

Return only the JSON object, with every key from OUTPUT SHAPE filled in from the resume text."""
    return prompt
