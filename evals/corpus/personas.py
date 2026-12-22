"""Ground truth for the file-based parsing eval.

Twelve made-up people. Every file in ``evals/corpus/files`` is rendered from
one of these records by ``build_corpus.py``, and the scorer compares a parse
against the same record, so the labels are correct by construction.

Everything here is synthetic: invented people, invented employers,
example.com emails and 555-01xx phone numbers. No real resume was used as a
source, and none may ever be added (see the PII rules in .gitignore).

The wording is deliberately awkward for parsers in the ways real resumes are:
employer names with inner capitals (BrightPath, McAllister), bullets that
start "Led a team" or "Was a mentor" (a one-letter word after a short one),
bullets long enough to wrap onto a second line, the same title at two
employers, two titles at one employer, year-only dates, a gap in employment.

Dates are stored as "YYYY-MM", "YYYY" or "present". ``date_style`` and
``date_sep`` only control how a file prints them.
"""
from __future__ import annotations

from typing import Any, Dict, List

PERSONAS: List[Dict[str, Any]] = [
    {
        "id": "c01",
        "kind": "software engineer, three jobs, projects and certifications",
        "name": "Priya Raman",
        "email": "priya.raman@example.com",
        "phone": "(512) 555-0114",
        "location": "Austin, TX",
        "linkedin": "linkedin.com/in/priya-raman-example",
        "summary": (
            "Backend engineer with eleven years of experience building logistics and "
            "billing systems, most recently leading a platform team."
        ),
        "date_style": "mon_yyyy",
        "date_sep": " – ",
        "experience": [
            {
                "title": "Senior Software Engineer",
                "company": "BrightPath Logistics",
                "location": "Austin, TX",
                "start": "2021-06",
                "end": "present",
                "bullets": [
                    "Led a team of 6 engineers rebuilding the dispatch platform in TypeScript and PostgreSQL, cutting median route-planning time from 14 seconds to 3",
                    "Designed an event-driven billing service on AWS Lambda that processes 2.4M invoices a month with 99.98% uptime",
                    "Introduced GitHub Actions pipelines and trunk-based development, reducing release lead time from 9 days to 1",
                ],
            },
            {
                "title": "Software Engineer",
                "company": "DataForge Systems",
                "location": "Dallas, TX",
                "start": "2018-02",
                "end": "2021-05",
                "bullets": [
                    "Built a JavaScript SDK used by 140 customer integrations and wrote the public API reference",
                    "Migrated a MySQL monolith to PostgreSQL with zero downtime across 3 maintenance windows",
                    "Ran a pilot of feature flags that became the standard rollout process for 5 product teams",
                ],
            },
            {
                "title": "Junior Developer",
                "company": "McAllister & Reyes Consulting",
                "location": "Houston, TX",
                "start": "2015-08",
                "end": "2018-01",
                "bullets": [
                    "Developed internal reporting tools in Python and Django for a 40-person consulting practice",
                    "Automated a weekly client data export that had taken an analyst 6 hours to prepare by hand",
                ],
            },
        ],
        "education": [
            {
                "institution": "University of Houston",
                "degree": "Bachelor of Science",
                "degree_aliases": ["Bachelor of Science", "BS", "B.S."],
                "field": "Computer Science",
                "year": "2015",
            }
        ],
        "skills": ["TypeScript", "JavaScript", "Python", "PostgreSQL", "AWS", "Docker", "Kubernetes", "GitHub Actions"],
        "certifications": [
            {
                "name": "AWS Certified Solutions Architect - Associate",
                "aliases": ["AWS Certified Solutions Architect"],
                "issuer": "Amazon Web Services",
                "year": "2022",
            },
            {
                "name": "Certified Kubernetes Application Developer",
                "aliases": ["Certified Kubernetes Application Developer", "CKAD"],
                "issuer": "Cloud Native Computing Foundation",
                "year": "2023",
            },
        ],
        "projects": [
            {
                "name": "OpenRoute Visualizer",
                "description": "Open-source map tool for comparing delivery routes, built with React and Mapbox",
            },
            {
                "name": "PagerLite",
                "description": "On-call rotation bot for Slack used by 30 small teams",
            },
        ],
    },
    {
        "id": "c02",
        "kind": "registered nurse, four jobs, two titles at one employer",
        "name": "Denise Okafor",
        "email": "denise.okafor@example.com",
        "phone": "(614) 555-0142",
        "location": "Columbus, OH",
        "summary": (
            "Registered nurse with fourteen years in medical-surgical and telemetry "
            "units, the last five as a charge nurse."
        ),
        "date_style": "mm/yyyy",
        "date_sep": " - ",
        "experience": [
            {
                "title": "Charge Nurse",
                "company": "Riverbend Medical Center",
                "location": "Columbus, OH",
                "start": "2020-09",
                "end": "present",
                "bullets": [
                    "Supervise a 28-bed medical-surgical unit and coordinate assignments for 9 nurses per shift",
                    "Cut patient falls 31% in one year by introducing hourly rounding and a bedside handoff checklist",
                    "Precept 4 to 6 new graduate nurses each year through a 12-week orientation",
                ],
            },
            {
                "title": "Staff Nurse",
                "company": "Riverbend Medical Center",
                "location": "Columbus, OH",
                "start": "2016-07",
                "end": "2020-08",
                "bullets": [
                    "Provided direct care for 5 to 6 post-operative patients per shift on a medical-surgical floor",
                    "Served as a superuser during the hospital's move to a new electronic health record",
                ],
            },
            {
                "title": "Travel Nurse",
                "company": "NorthStar Health Staffing",
                "location": "Toledo, OH",
                "start": "2014-01",
                "end": "2016-06",
                "bullets": [
                    "Completed 6 thirteen-week contracts in telemetry and step-down units across Ohio and Michigan",
                    "Floated between units with one shift of orientation and maintained a full patient load",
                ],
            },
            {
                "title": "Licensed Practical Nurse",
                "company": "Maple Grove Care Center",
                "location": "Dayton, OH",
                "start": "2011-05",
                "end": "2013-12",
                "bullets": [
                    "Administered medications and wound care for 22 long-term care residents",
                ],
            },
        ],
        "education": [
            {
                "institution": "Ohio State University",
                "degree": "Bachelor of Science in Nursing",
                "degree_aliases": ["Bachelor of Science in Nursing", "Bachelor of Science", "BSN", "B.S.N."],
                "field": "Nursing",
                "year": "2016",
            },
            {
                "institution": "Sinclair Community College",
                "degree": "Diploma",
                "degree_aliases": ["Diploma"],
                "field": "Practical Nursing",
                "year": "2011",
            },
        ],
        "skills": ["Patient Assessment", "IV Therapy", "Wound Care", "Telemetry", "Epic", "Medication Administration"],
        "certifications": [
            {
                "name": "Basic Life Support (BLS)",
                "aliases": ["Basic Life Support", "BLS"],
                "issuer": "American Heart Association",
                "year": "2024",
            },
            {
                "name": "Advanced Cardiovascular Life Support (ACLS)",
                "aliases": ["Advanced Cardiovascular Life Support", "ACLS"],
                "issuer": "American Heart Association",
                "year": "2024",
            },
            {
                "name": "Certified Medical-Surgical Registered Nurse (CMSRN)",
                "aliases": ["Certified Medical-Surgical Registered Nurse", "CMSRN"],
                "issuer": "Medical-Surgical Nursing Certification Board",
                "year": "2019",
            },
        ],
        "projects": [],
    },
    {
        "id": "c03",
        "kind": "warehouse worker, three jobs, year-only dates, accented name",
        "name": "Tomás Herrera",
        "email": "tomas.herrera@example.com",
        "phone": "(775) 555-0167",
        "location": "Reno, NV",
        "summary": "Warehouse lead with eleven years in distribution centers and a clean safety record.",
        "date_style": "yyyy",
        "date_sep": " - ",
        "experience": [
            {
                "title": "Warehouse Lead",
                "company": "Sierra Freight Distribution",
                "location": "Reno, NV",
                "start": "2021",
                "end": "present",
                "bullets": [
                    "Lead a crew of 12 on second shift handling 300 inbound pallets a night",
                    "Trained 20 new hires on RF scanners and safe lifting",
                ],
            },
            {
                "title": "Forklift Operator",
                "company": "HighDesert Supply Co.",
                "location": "Sparks, NV",
                "start": "2017",
                "end": "2021",
                "bullets": [
                    "Operated sit-down and reach forklifts in a 400,000 sq ft warehouse with zero recordable incidents",
                    "Loaded 25 to 30 outbound trailers per shift",
                ],
            },
            {
                "title": "Picker / Packer",
                "company": "QuickShip Fulfillment",
                "location": "Reno, NV",
                "start": "2015",
                "end": "2017",
                "bullets": [
                    "Picked and packed 180 orders per shift at 99.6% accuracy",
                ],
            },
        ],
        "education": [
            {
                "institution": "Truckee Meadows High School",
                "degree": "High School Diploma",
                "degree_aliases": ["High School Diploma", "Diploma"],
                "field": "",
                "year": "2014",
            }
        ],
        "skills": ["Forklift Operation", "RF Scanners", "Inventory Control", "Shipping and Receiving", "Bilingual English/Spanish"],
        "certifications": [
            {
                "name": "OSHA 10-Hour General Industry",
                "aliases": ["OSHA 10-Hour General Industry", "OSHA 10"],
                "issuer": "OSHA",
                "year": "2021",
            },
            {
                "name": "Forklift Operator Certification",
                "aliases": ["Forklift Operator Certification", "Forklift Operator"],
                "issuer": "National Safety Council",
                "year": "2023",
            },
        ],
        "projects": [],
    },
    {
        "id": "c04",
        "kind": "accountant, promoted within one employer",
        "name": "Hannah Lindqvist",
        "email": "hannah.lindqvist@example.com",
        "phone": "(612) 555-0193",
        "location": "Minneapolis, MN",
        "linkedin": "linkedin.com/in/hannah-lindqvist-example",
        "summary": "Senior accountant with ten years in banking and distribution, focused on a faster and cleaner close.",
        "date_style": "month_yyyy",
        "date_sep": " – ",
        "experience": [
            {
                "title": "Senior Accountant",
                "company": "Northfield Cooperative Bank",
                "location": "Minneapolis, MN",
                "start": "2022-01",
                "end": "present",
                "bullets": [
                    "Own month-end close for 4 entities and shortened the close from 9 business days to 5",
                    "Prepared a quarterly allowance analysis reviewed by the CFO and external auditors",
                    "Built a reconciliation workbook in Excel and Power Query that removed 12 hours of manual work a month",
                ],
            },
            {
                "title": "Staff Accountant",
                "company": "Northfield Cooperative Bank",
                "location": "Minneapolis, MN",
                "start": "2019-03",
                "end": "2021-12",
                "bullets": [
                    "Reconciled 45 general ledger accounts each month and cleared a 2-year backlog of unreconciled items",
                    "Processed fixed asset additions and depreciation in QuickBooks Enterprise",
                ],
            },
            {
                "title": "Accounts Payable Specialist",
                "company": "Lakeshore Building Supply",
                "location": "St. Paul, MN",
                "start": "2016-06",
                "end": "2019-02",
                "bullets": [
                    "Processed 600 vendor invoices a month with three-way matching",
                    "Was a key user in the move from paper checks to ACH payments",
                ],
            },
        ],
        "education": [
            {
                "institution": "University of Minnesota",
                "degree": "Bachelor of Science",
                "degree_aliases": ["Bachelor of Science", "BS", "B.S."],
                "field": "Accounting",
                "year": "2016",
            }
        ],
        "skills": ["Month-End Close", "Account Reconciliation", "QuickBooks", "Excel", "Power Query", "GAAP"],
        "certifications": [
            {
                "name": "Certified Public Accountant (CPA)",
                "aliases": ["Certified Public Accountant", "CPA"],
                "issuer": "Minnesota Board of Accountancy",
                "year": "2021",
            }
        ],
        "projects": [],
    },
    {
        "id": "c05",
        "kind": "military resume: Army veteran with one civilian job",
        "name": "Darnell Whitaker",
        "email": "darnell.whitaker@example.com",
        "phone": "(254) 555-0128",
        "location": "Killeen, TX",
        "summary": (
            "Operations supervisor and Army veteran with thirteen years of logistics "
            "experience and an active Secret clearance."
        ),
        "date_style": "mon_yyyy",
        "date_sep": " - ",
        "military": {
            "branch": "U.S. Army",
            "rank": "Staff Sergeant (E-6)",
            "clearance": "Secret",
            "awards": ["Army Commendation Medal", "Army Achievement Medal (2)"],
        },
        "experience": [
            {
                "title": "Operations Supervisor",
                "company": "Lone Star Transit Authority",
                "location": "Killeen, TX",
                "start": "2022-04",
                "end": "present",
                "bullets": [
                    "Schedule and dispatch 64 bus operators across 3 depots",
                    "Reduced missed pullouts 40% by rebuilding the standby roster",
                ],
            },
            {
                "title": "Unit Supply Sergeant",
                "company": "U.S. Army",
                "company_aliases": ["US Army", "United States Army", "Army"],
                "location": "Fort Cavazos, TX",
                "start": "2017-06",
                "end": "2022-03",
                "military": True,
                "bullets": [
                    "Accounted for $18M of equipment across a 140-soldier company with no losses in 3 consecutive inventories",
                    "Supervised and trained 5 supply specialists",
                    "Planned and ran a deployment of 12 shipping containers to Poland on a 3-week timeline",
                ],
            },
            {
                "title": "Supply Specialist",
                "company": "U.S. Army",
                "company_aliases": ["US Army", "United States Army", "Army"],
                "location": "Fort Bragg, NC",
                "start": "2013-08",
                "end": "2017-05",
                "military": True,
                "bullets": [
                    "Issued and tracked weapons, vehicles and field gear for an airborne infantry battalion",
                    "Processed 200 supply requests a month in GCSS-Army",
                ],
            },
        ],
        "education": [
            {
                "institution": "Central Texas College",
                "degree": "Associate of Applied Science",
                "degree_aliases": ["Associate of Applied Science", "AAS", "A.A.S."],
                "field": "Business Management",
                "year": "2021",
            }
        ],
        "skills": ["Logistics", "Inventory Management", "GCSS-Army", "Dispatch", "Team Leadership", "Microsoft Excel"],
        "certifications": [
            {
                "name": "Certified Logistics Associate (CLA)",
                "aliases": ["Certified Logistics Associate", "CLA"],
                "issuer": "Manufacturing Skill Standards Council",
                "year": "2022",
            },
            {
                "name": "Lean Six Sigma Green Belt",
                "aliases": ["Lean Six Sigma Green Belt", "Six Sigma Green Belt"],
                "issuer": "",
                "year": "2023",
            },
        ],
        "projects": [],
    },
    {
        "id": "c06",
        "kind": "military resume: Navy veteran, federal style with hours and supervisors",
        "name": "Alicia Tran",
        "email": "alicia.tran@example.com",
        "phone": "(757) 555-0176",
        "location": "Norfolk, VA",
        "summary": (
            "Program analyst and Navy veteran with fifteen years in supply and budget "
            "work. Secret clearance. Veterans' preference: 5 points."
        ),
        "date_style": "mm/yyyy",
        "date_sep": " to ",
        "federal": True,
        "military": {
            "branch": "U.S. Navy",
            "rank": "Petty Officer First Class (E-6)",
            "clearance": "Secret",
            "awards": ["Navy and Marine Corps Achievement Medal (3)", "Good Conduct Medal (3)"],
        },
        "experience": [
            {
                "title": "Program Analyst",
                "company": "Fleet Readiness Support Office",
                "location": "Norfolk, VA",
                "start": "2021-10",
                "end": "present",
                "grade": "GS-0343-11",
                "hours": "40",
                "supervisor": "Gregory Banks, (757) 555-0101, may contact",
                "bullets": [
                    "Track a $42M annual maintenance budget and brief the director monthly on obligations and variances",
                    "Wrote a standard operating procedure for contract closeouts that cut the open backlog from 210 files to 35",
                    "Coordinate data calls across 6 divisions and consolidate responses for headquarters",
                ],
            },
            {
                "title": "Logistics Specialist First Class",
                "company": "U.S. Navy",
                "company_aliases": ["US Navy", "United States Navy", "Navy"],
                "location": "Norfolk, VA",
                "start": "2015-03",
                "end": "2021-09",
                "military": True,
                "hours": "50",
                "supervisor": "Renee Castillo, (757) 555-0102, may contact",
                "bullets": [
                    "Managed a shipboard inventory of 11,000 repair parts valued at $9M with 99% location accuracy",
                    "Led a division of 14 sailors through 2 deployments and a supply management inspection graded outstanding",
                    "Processed 1,500 requisitions per quarter and cut average wait time for critical parts from 12 days to 4",
                ],
            },
            {
                "title": "Logistics Specialist Third Class",
                "company": "U.S. Navy",
                "company_aliases": ["US Navy", "United States Navy", "Navy"],
                "location": "Mayport, FL",
                "start": "2011-07",
                "end": "2015-02",
                "military": True,
                "hours": "50",
                "supervisor": "Marcus Field, (904) 555-0103, do not contact",
                "bullets": [
                    "Received, stowed and issued material for an aviation squadron of 300 personnel",
                    "Was a hazardous material coordinator and passed 3 safety audits with no findings",
                ],
            },
        ],
        "education": [
            {
                "institution": "Old Dominion University",
                "degree": "Bachelor of Science",
                "degree_aliases": ["Bachelor of Science", "BS", "B.S."],
                "field": "Business Administration",
                "year": "2020",
            }
        ],
        "skills": ["Budget Analysis", "Contract Closeout", "Navy ERP", "Inventory Management", "Microsoft Power BI", "Briefing"],
        "certifications": [
            {
                "name": "Project Management Professional (PMP)",
                "aliases": ["Project Management Professional", "PMP"],
                "issuer": "Project Management Institute",
                "year": "2023",
            },
            {
                "name": "Certified Defense Financial Manager (CDFM)",
                "aliases": ["Certified Defense Financial Manager", "CDFM"],
                "issuer": "",
                "year": "2022",
            },
        ],
        "projects": [],
    },
    {
        "id": "c07",
        "kind": "one job held for twelve years, no certifications",
        "name": "Carol Ann Whitfield",
        "email": "carol.whitfield@example.com",
        "phone": "(918) 555-0155",
        "location": "Tulsa, OK",
        "summary": "Front office administrator with twelve years at one dental practice.",
        "date_style": "yyyy",
        "date_sep": " - ",
        "experience": [
            {
                "title": "Administrative Assistant",
                "company": "Greenfield Family Dental",
                "location": "Tulsa, OK",
                "start": "2014",
                "end": "present",
                "bullets": [
                    "Run the front desk for a 3-dentist practice seeing 70 patients a day",
                    "Schedule appointments, verify insurance and collect copays in Dentrix",
                    "Order clinical and office supplies and keep spending within a $4,000 monthly budget",
                    "Trained 6 front office hires over 9 years",
                    "Set up a text reminder system that cut no-shows from 11% to 4%",
                ],
            }
        ],
        "education": [
            {
                "institution": "Tulsa Community College",
                "degree": "Associate of Arts",
                "degree_aliases": ["Associate of Arts", "AA", "A.A."],
                "field": "Business",
                "year": "2013",
            }
        ],
        "skills": ["Dentrix", "Insurance Verification", "Scheduling", "Microsoft Office", "Multi-line Phones"],
        "certifications": [],
        "projects": [],
    },
    {
        "id": "c08",
        "kind": "one job: new graduate with an internship and projects",
        "name": "Jamal Edwards",
        "email": "jamal.edwards@example.com",
        "phone": "(404) 555-0131",
        "location": "Atlanta, GA",
        "linkedin": "linkedin.com/in/jamal-edwards-example",
        "summary": "Statistics graduate looking for a first full-time analyst role.",
        "date_style": "mon_yyyy",
        "date_sep": " – ",
        "experience": [
            {
                "title": "Data Analyst Intern",
                "company": "PeachTree Mobility",
                "location": "Atlanta, GA",
                "start": "2025-05",
                "end": "2025-08",
                "bullets": [
                    "Built a Tableau dashboard tracking scooter utilization across 14 neighborhoods",
                    "Wrote SQL queries against a 60M-row trips table to find the 5 lowest-performing parking zones",
                    "Presented findings to the operations director, who moved 120 scooters as a result",
                ],
            }
        ],
        "education": [
            {
                "institution": "Georgia State University",
                "degree": "Bachelor of Science",
                "degree_aliases": ["Bachelor of Science", "BS", "B.S."],
                "field": "Statistics",
                "year": "2026",
            }
        ],
        "skills": ["SQL", "Python", "Tableau", "scikit-learn", "Excel", "React"],
        "certifications": [
            {
                "name": "Google Data Analytics Certificate",
                "aliases": ["Google Data Analytics Certificate", "Google Data Analytics"],
                "issuer": "Google",
                "year": "2025",
            }
        ],
        "projects": [
            {
                "name": "Transit Delay Predictor",
                "description": "Capstone project predicting city bus delays from weather and event data with scikit-learn; reached 81% accuracy",
            },
            {
                "name": "Campus Food Map",
                "description": "React app listing free food events, used by 900 students in its first semester",
            },
        ],
    },
    {
        "id": "c09",
        "kind": "IT contractor, seven short jobs over two pages",
        "name": "Robert Nakamura",
        "email": "robert.nakamura@example.com",
        "phone": "(602) 555-0189",
        "location": "Phoenix, AZ",
        "summary": (
            "Systems administrator with ten years of hands-on support experience, "
            "most of it on contract through staffing agencies."
        ),
        "date_style": "mm/yyyy",
        "date_sep": " - ",
        "experience": [
            {
                "title": "Systems Administrator (Contract)",
                "title_aliases": ["Systems Administrator"],
                "company": "Cactus Valley Credit Union",
                "location": "Phoenix, AZ",
                "start": "2025-02",
                "end": "present",
                "bullets": [
                    "Administer 180 Windows Server and 40 Linux virtual machines on VMware vSphere",
                    "Patched the full server fleet monthly with a 98% first-pass success rate",
                ],
            },
            {
                "title": "Desktop Support Technician (Contract)",
                "title_aliases": ["Desktop Support Technician"],
                "company": "SunPeak Insurance Group",
                "location": "Tempe, AZ",
                "start": "2024-03",
                "end": "2025-01",
                "bullets": [
                    "Resolved 25 to 30 tickets a day for 900 users in ServiceNow",
                    "Imaged and deployed 450 laptops during a Windows 11 refresh",
                ],
            },
            {
                "title": "Network Technician (Contract)",
                "title_aliases": ["Network Technician"],
                "company": "Red Rock School District",
                "location": "Mesa, AZ",
                "start": "2023-06",
                "end": "2024-02",
                "bullets": [
                    "Replaced 300 access points and 60 switches across 22 campuses over one summer",
                ],
            },
            {
                "title": "Help Desk Analyst (Contract)",
                "title_aliases": ["Help Desk Analyst"],
                "company": "DesertBloom Healthcare",
                "location": "Scottsdale, AZ",
                "start": "2022-09",
                "end": "2023-05",
                "bullets": [
                    "Answered 50 calls a day at a hospital service desk with a 92% first-call resolution rate",
                    "Reset credentials and unlocked accounts in Active Directory and Epic",
                ],
            },
            {
                "title": "IT Support Specialist",
                "company": "Copper State Title Agency",
                "location": "Phoenix, AZ",
                "start": "2020-01",
                "end": "2022-08",
                "bullets": [
                    "Was the sole IT person for a 75-employee company with 4 branch offices",
                    "Moved email from an on-premises Exchange server to Microsoft 365 over a single weekend",
                ],
            },
            {
                "title": "Field Technician (Contract)",
                "title_aliases": ["Field Technician"],
                "company": "TechBridge Staffing",
                "location": "Glendale, AZ",
                "start": "2018-10",
                "end": "2019-12",
                "bullets": [
                    "Completed 6 to 8 on-site service calls a day for retail point-of-sale systems",
                ],
            },
            {
                "title": "Computer Repair Technician",
                "company": "Valley PC Repair",
                "location": "Chandler, AZ",
                "start": "2016-05",
                "end": "2018-09",
                "bullets": [
                    "Diagnosed and repaired 15 customer desktops and laptops a day",
                ],
            },
        ],
        "education": [
            {
                "institution": "Mesa Community College",
                "degree": "Associate of Applied Science",
                "degree_aliases": ["Associate of Applied Science", "AAS", "A.A.S."],
                "field": "Information Technology",
                "year": "2016",
            }
        ],
        "skills": ["Windows Server", "Active Directory", "VMware vSphere", "Microsoft 365", "ServiceNow", "PowerShell", "Cisco Meraki"],
        "certifications": [
            {"name": "CompTIA A+", "aliases": ["CompTIA A+", "A+"], "issuer": "CompTIA", "year": "2017"},
            {"name": "CompTIA Network+", "aliases": ["CompTIA Network+", "Network+"], "issuer": "CompTIA", "year": "2019"},
            {"name": "CompTIA Security+", "aliases": ["CompTIA Security+", "Security+"], "issuer": "CompTIA", "year": "2021"},
            {
                "name": "Microsoft 365 Certified: Modern Desktop Administrator Associate",
                "aliases": ["Modern Desktop Administrator Associate", "Modern Desktop Administrator"],
                "issuer": "Microsoft",
                "year": "2023",
            },
        ],
        "projects": [],
    },
    {
        "id": "c10",
        "kind": "sales manager, four jobs, a gap in employment, apostrophe in name",
        "name": "Siobhan O'Connell",
        "email": "siobhan.oconnell@example.com",
        "phone": "(617) 555-0147",
        "location": "Boston, MA",
        "linkedin": "linkedin.com/in/siobhan-oconnell-example",
        "summary": "Software sales leader with twelve years of quota-carrying experience in New England.",
        "date_style": "month_yyyy",
        "date_sep": " to ",
        "experience": [
            {
                "title": "Regional Sales Manager",
                "company": "ClearWave Software",
                "location": "Boston, MA",
                "start": "2023-01",
                "end": "present",
                "bullets": [
                    "Manage 9 account executives covering New England and grew regional revenue from $6.1M to $9.4M in 2 years",
                    "Rebuilt the territory plan in Salesforce so that each rep carries 60 to 70 named accounts",
                    "Hired and ramped 5 reps, 4 of whom hit quota within their first 2 full quarters",
                ],
            },
            {
                "title": "Senior Account Executive",
                "company": "NetSpring Technologies",
                "location": "Cambridge, MA",
                "start": "2018-04",
                "end": "2021-10",
                "bullets": [
                    "Closed $2.8M in new business in 2020 and finished at 134% of quota",
                    "Won a 3-year, $1.1M contract with a regional hospital network after a 9-month sales cycle",
                ],
            },
            {
                "title": "Account Executive",
                "company": "BlueHarbor Payments",
                "location": "Providence, RI",
                "start": "2015-06",
                "end": "2018-03",
                "bullets": [
                    "Sold payment processing to restaurants and retailers and averaged 22 new merchants a month",
                    "Ranked in the top 10% of 85 reps for 2 consecutive years",
                ],
            },
            {
                "title": "Sales Development Representative",
                "company": "McKenna-Doyle Office Systems",
                "location": "Worcester, MA",
                "start": "2013-09",
                "end": "2015-05",
                "bullets": [
                    "Made 80 outbound calls a day and booked 15 qualified meetings a month",
                ],
            },
        ],
        "education": [
            {
                "institution": "University of Massachusetts Amherst",
                "degree": "Bachelor of Arts",
                "degree_aliases": ["Bachelor of Arts", "BA", "B.A."],
                "field": "Communication",
                "year": "2013",
            }
        ],
        "skills": ["Salesforce", "Territory Planning", "Forecasting", "Contract Negotiation", "HubSpot", "MEDDIC"],
        "certifications": [
            {
                "name": "Salesforce Certified Administrator",
                "aliases": ["Salesforce Certified Administrator", "Salesforce Administrator"],
                "issuer": "Salesforce",
                "year": "2019",
            }
        ],
        "projects": [],
    },
    {
        "id": "c11",
        "kind": "electrician, licenses, year-only dates written with 'to'",
        "name": "Wayne Kowalczyk",
        "email": "wayne.kowalczyk@example.com",
        "phone": "(412) 555-0162",
        "location": "Pittsburgh, PA",
        "summary": "Licensed journeyman electrician with fourteen years of commercial and industrial experience.",
        "date_style": "yyyy",
        "date_sep": " to ",
        "experience": [
            {
                "title": "Journeyman Electrician",
                "company": "Three Rivers Electric Co.",
                "location": "Pittsburgh, PA",
                "start": "2019",
                "end": "present",
                "bullets": [
                    "Install and troubleshoot 480V three-phase systems in commercial and light industrial buildings",
                    "Ran a crew of 4 on a 60,000 sq ft warehouse fit-out finished 2 weeks ahead of schedule",
                    "Read blueprints and bend conduit up to 4 inches",
                ],
            },
            {
                "title": "Apprentice Electrician",
                "company": "Allegheny Power & Light Contractors",
                "location": "Pittsburgh, PA",
                "start": "2014",
                "end": "2019",
                "bullets": [
                    "Completed an 8,000-hour apprenticeship covering residential, commercial and industrial work",
                    "Pulled wire, mounted panels and terminated devices under a journeyman's supervision",
                ],
            },
            {
                "title": "Electrical Helper",
                "company": "Steel City Home Services",
                "location": "Bethel Park, PA",
                "start": "2012",
                "end": "2014",
                "bullets": [
                    "Assisted with service upgrades and rewiring in older homes",
                ],
            },
        ],
        "education": [
            {
                "institution": "Western Pennsylvania Electrical Training Center",
                "degree": "Apprenticeship Certificate",
                "degree_aliases": ["Apprenticeship Certificate", "Certificate", "Apprenticeship"],
                "field": "Inside Wireman",
                "year": "2019",
            }
        ],
        "skills": ["Conduit Bending", "Blueprint Reading", "Motor Controls", "PLC Troubleshooting", "NEC Code"],
        "certifications": [
            {
                "name": "Pennsylvania Journeyman Electrician License",
                "aliases": ["Journeyman Electrician License", "Journeyman Electrician"],
                "issuer": "",
                "year": "2019",
            },
            {
                "name": "OSHA 30-Hour Construction",
                "aliases": ["OSHA 30-Hour Construction", "OSHA 30"],
                "issuer": "OSHA",
                "year": "2020",
            },
            {
                "name": "NFPA 70E Electrical Safety",
                "aliases": ["NFPA 70E Electrical Safety", "NFPA 70E"],
                "issuer": "",
                "year": "2022",
            },
        ],
        "projects": [],
    },
    {
        "id": "c12",
        "kind": "customer service, the same title at two employers",
        "name": "Mei-Ling Zhao",
        "email": "meiling.zhao@example.com",
        "phone": "(916) 555-0119",
        "location": "Sacramento, CA",
        "summary": "Customer service representative with nine years of phone, chat and in-person experience.",
        "date_style": "mon_yyyy",
        "date_sep": " - ",
        "experience": [
            {
                "title": "Customer Service Representative",
                "company": "GoldenState Utilities",
                "location": "Sacramento, CA",
                "start": "2022-11",
                "end": "present",
                "bullets": [
                    "Handle 70 billing and outage calls a day with a 94% satisfaction score",
                    "Was a mentor for 8 new representatives during their first 30 days",
                ],
            },
            {
                "title": "Customer Service Representative",
                "company": "HomeFirst Warranty",
                "location": "Roseville, CA",
                "start": "2019-08",
                "end": "2022-10",
                "bullets": [
                    "Resolved 55 warranty claims a day by phone and chat",
                    "Wrote 12 help-center articles that reduced repeat contacts 18%",
                ],
            },
            {
                "title": "Cashier",
                "company": "FreshWay Markets",
                "location": "Elk Grove, CA",
                "start": "2017-06",
                "end": "2019-07",
                "bullets": [
                    "Ran a register and self-checkout area serving 400 customers a shift",
                ],
            },
        ],
        "education": [
            {
                "institution": "Sacramento City College",
                "degree": "Associate of Arts",
                "degree_aliases": ["Associate of Arts", "AA", "A.A."],
                "field": "Communication Studies",
                "year": "2019",
            }
        ],
        "skills": ["Zendesk", "Salesforce Service Cloud", "De-escalation", "Billing", "Bilingual English/Mandarin"],
        "certifications": [],
        "projects": [],
    },
]

BY_ID: Dict[str, Dict[str, Any]] = {p["id"]: p for p in PERSONAS}

# Which file types each person is rendered as. The mix is chosen so every
# layout appears for several people and every person appears in several
# layouts. Photos and screenshots are single images, so they are only used for
# people whose resume fits on one page.
VARIANTS: Dict[str, List[str]] = {
    "c01": ["txt", "pdf_single", "pdf_two_column", "docx", "pdf_scan"],
    "c02": ["pdf_single", "pdf_table", "docx_table", "docx_two_column"],
    "c03": ["pdf_single", "docx", "jpg_photo", "doc_legacy"],
    "c04": ["pdf_two_column", "docx_two_column", "pdf_table"],
    "c05": ["txt", "pdf_single", "docx", "pdf_scan"],
    "c06": ["pdf_single", "docx_table", "doc_legacy"],
    "c07": ["pdf_single", "pdf_two_column", "docx", "png_screenshot"],
    "c08": ["pdf_single", "pdf_two_column", "docx", "jpg_photo"],
    "c09": ["pdf_single", "pdf_table", "docx_table", "pdf_scan"],
    "c10": ["pdf_single", "pdf_two_column", "docx_two_column", "doc_legacy"],
    "c11": ["docx", "pdf_table", "jpg_photo"],
    "c12": ["txt", "pdf_single", "docx_header", "png_screenshot"],
}

# What each layout is there to test, in plain words (used in the report).
VARIANT_NOTES: Dict[str, str] = {
    "txt": "plain text file",
    "pdf_single": "PDF, one column, dates right-aligned",
    "pdf_two_column": "PDF with a sidebar next to the job history",
    "pdf_table": "PDF where jobs sit in a table with borders",
    "pdf_scan": "scanned PDF (pictures of pages, no text inside)",
    "docx": "Word file, one column",
    "docx_table": "Word file where jobs sit in a table",
    "docx_two_column": "Word file with a sidebar (two-cell table)",
    "docx_header": "Word file with contact details in the page header",
    "doc_legacy": "old Word .doc file",
    "jpg_photo": "phone photo of a printed page (JPG)",
    "png_screenshot": "screenshot of a resume (PNG)",
}

EXTENSIONS: Dict[str, str] = {
    "txt": "txt",
    "pdf_single": "pdf",
    "pdf_two_column": "pdf",
    "pdf_table": "pdf",
    "pdf_scan": "pdf",
    "docx": "docx",
    "docx_table": "docx",
    "docx_two_column": "docx",
    "docx_header": "docx",
    "doc_legacy": "doc",
    "jpg_photo": "jpg",
    "png_screenshot": "png",
}


def file_name(persona_id: str, variant: str) -> str:
    """File names avoid the words the .gitignore PII rules look for."""
    return f"{persona_id}-{variant.replace('_', '-')}.{EXTENSIONS[variant]}"
