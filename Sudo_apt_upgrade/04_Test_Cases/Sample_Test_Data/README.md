# Synthetic test inputs

The CSV files are byte-for-byte copies of the V1 inputs in `01_Source_Code/Other_Files/datasets/official`. Use the runtime catalog command for the actual import. Read IDs as strings and use UTF-8 with BOM support.

| File | Records | Use |
| --- | ---: | --- |
| grievance_category_master.csv | 30 | Service, priority, SLA, department, privacy and closure rules |
| department_directory.csv | 20 | Department routing and simulated delivery metadata |
| mock_grievance_history.csv | 800 | Historical references screened for retrieval eligibility |

[scenarios.json](scenarios.json) gives inputs for all seven extensions and WhatsApp. The two JPEGs are deterministic synthetic patterns from the project's field verification tests. Reuse before.jpg as the first after-photo to trigger a match, then supply replacement.jpg. They do not depict a real repair. The hotspot dates are offsets for a test fixture. Use the automated test for controlled historical timing.

The source also includes V2, V3, V4 and invalid policy files under `datasets/policy`. Keep invalid replacements in temporary copies. Contacts in the directory are demonstration data. Do not send them messages.
