# HackFusion 4.0 · evaluation handoff

Application snapshot **1b37f50**. The team folder is named `Sudo_apt_upgrade` using the supplied filename. The presentation is the supplied file renamed to match the required layout. The documentation is based on the implementation, official datasets, evaluation requirements and local checks.

| Required item | Location |
| --- | --- |
| Frontend, Backend, Database, Other_Files | [Source and dependency manifests](../01_Source_Code/) · [Reconstruction script](../01_Source_Code/prepare.py) |
| README, project overview and architecture | [Overview](README.md) · [PDF](Project_Overview.pdf) · [PNG](Architecture_Diagram.png) · [Vector diagram](Architecture_Diagram.svg) |
| Demo screenshots | [Screen index](../03_Demo/Screenshots/README.md) |
| Seven extensions and additional workflows | [Test report](../04_Test_Cases/Test_Cases.pdf) · [Sample inputs](../04_Test_Cases/Sample_Test_Data/) |
| Supplied presentation | [Original PowerPoint](../05_Presentation/Project_Presentation.pptx) |
| System and dependencies | [Installation](../06_Setup_Instructions/Installation_Guide.md) · [Requirements](../06_Setup_Instructions/Requirements.txt) · [Environment](../06_Setup_Instructions/Environment_Configuration.md) |

## Local verification

The complete check ran from a clean export of application revision 1b37f50. Additional browser capture calls were confined to the temporary test copy. The controller used local Postgres, Redis, synthetic JWTs and controlled service fixtures. The suite includes real browser interactions and a local Celery broker test. It does not establish external delivery, hosted access or deployment performance.

| Gate | Result on 31 December 2026 |
| --- | --- |
| npm ci, ESLint, TypeScript and Vite | Passed. npm reported two moderate vulnerabilities. |
| Frozen uv install, Ruff lint and format | Passed |
| Alembic upgrade on fresh test database | Passed |
| Backend pytest | 653 passed, 1 skipped in 76.55 seconds |
| Chrome end-to-end pytest | 13 passed in 115.90 seconds |

The skipped test requires explicitly authorized live AI access. No live model credits or real citizen data are needed for these checks. Dependencies in the snapshot were left locked.

## Before submitting the GitHub link

- [ ] Confirm the submitted branch contains the complete team folder and root README. Check the [repository](https://github.com/Abhay98-dev/civic-ai) at the submitted revision. A local folder or unpushed branch is insufficient.
- [ ] Open the folder, PDFs, screenshots and PowerPoint from an evaluator-accessible session. If private, grant the designated evaluators access. Do not publish secrets.
- [ ] Check the target database version and eligible vectors. Rehearse with authorized Twilio and model accounts. Verify a sanitized shared trace signed out. Record missing integrations honestly.
- [ ] Confirm the updated deadline with organizers. Submit the accessible GitHub link through the [official form](https://forms.gle/a76dW7s59TbABTX4A) and retain the receipt.

For this release use the six submission folders as the evaluation record. Older engineering notes in Other_Files describe intermediate versions and earlier tests.
