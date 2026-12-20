## 4.3 Use Case Description

Evaluation contract update (2026-12-14): staff review uses the
[combined v0.2 instrument](backend/evaluation/guides/STAFF_REVIEW_V2.md), eight
candidates with two per department and a fixed maximum 12-tag subset. It measures
acceptance and pipeline improvement feedback, not algorithm accuracy or live UI
usability. The private response file is versioned; application API contracts and
use-case behavior are unchanged. Historical A/B materials remain separate.

### **UC-1 register account**

| Description | The system shall allow new users to create a system account by providing personal details, choosing an institutional role, and entering specific identifiers (ORCID or Portfolio). |
| :---- | :---- |
| **Actor(s)** | ACADEMIC STAFF, FACULTY ADMINISTRATOR |
| **Triggering Event** | Actor clicks the “Sign Up” button on the login interface.  |
| **Pre-condition** | Actor does not have an existing active account in the system.  Actor possesses a valid institutional email address.  |
| **Post-condition** | The account is created with a "Pending" status. Actor is restricted from accessing functional modules until administrative approval is granted. |
| **Flow of Events** | Actor accesses the registration interface Actor enters full name and institutional email address. Actor selects their role: Academic Staff or Faculty Administrator. If Academic Staff is selected: Actor must provide their unique 16-digit ORCID ID, department affiliation, and phone number. If Faculty Administrator is selected: Actor must select their specific Portfolio Role from Faculty Manager, Head of Department (HoD), Deputy Dean (Research) or Deputy Dean (Undergraduate/Postgraduate). Actor may optionally provide their 16-digit ORCID ID together with department affiliation and phone number to enable dual-role profiling. Actor sets a secure password and submits the registration form. System validates the input data (e.g., ORCID format and email uniqueness). System creates the account in a Pending status and notifies Actor to await approval.  |
| **Alternative Flow \- Dynamic Role Input**  | **@Step 3** System interface dynamically updates to show either the ORCID/Department fields or the Portfolio selection dropdown based on the role chosen.  |
| **Alternative Flow \- Dual-Role Registration** | **@Step 5.2** If Actor provides an ORCID ID while registering as an administrator, System shall flag the account as a "Dual-Role" user for automated data harvesting and profile generation.  |
| **Exception Flow \- Email Already Exists** | **@Step 7** If the institutional email is already registered, System prompts Actor to log in. |

### **UC-2 authorize registration**

| Description | The system allows the Faculty Manager (HR) administrator to review pending registration requests and either approve them to activate the account or reject them to remove the request from the system.  |
| :---- | :---- |
| **Actor(s)** | FACULTY MANAGER |
| **Triggering Event** | Actor accesses the "Pending Requests" section within the administrative dashboard.  |
| **Pre-condition** | A new user has successfully submitted a registration form. The user account is currently in a Pending status. Actor is logged in with Faculty Manager (HR) portfolio privileges. |
| **Post-condition** | The account status is updated to Active (if approved) or deleted from the system (if rejected). A system notification email is sent to the registrant informing them of the outcome. |
| **Flow of Events** | Actor accesses the User Management dashboard. System retrieves and displays a list of all registration requests currently in Pending status. Actor selects a specific pending request to review the registrant’s details (Name, Email, Role, and ORCID/Portfolio). Actor chooses to Approve the registration. System updates the account status to “Active” in the database. System triggers UC-5 to send an approval notification email to the user. |
| **Alternative Flow \- Rejection of Registration** | **@Step 4** Actor chooses to Reject the registration request: System deletes the pending registration record from the database. System triggers UC-5 to send a rejection notification email to the user. |

### **UC-3 login**

| Description | The system allows activated users to securely access the platform using their registered institutional email and password, subsequently redirecting them to their designated role-based dashboards or management portals. |
| :---- | :---- |
| **Actor(s)** | ACADEMIC STAFF, FACULTY ADMINISTRATOR |
| **Triggering Event** | Actor clicks the “Login” button on the authentication interface.  |
| **Pre-condition** | Actor has a registered account in the system. Actor’s account status has been set to “Active” by a Faculty Manager (HR) administrator. |
| **Post-condition** | Actor is successfully authenticated and a secure session is established. Actor is redirected to their authorized functional module based on their role and portfolio. |
| **Flow of Events** | Actor enters their institutional email and password. Actor click the “Login” button. System validates the credentials against the database records. System identifies the user’s role (Academic Staff or Faculty Administrator) and assigned portfolio. System grants access and redirect Actor to the appropriate interface. |
| **Alternative Flow \- Initial Data Sync** | **@Step 5** If Actor is an Academic Staff member logging in for the first time since account activation, System shall automatically trigger the automated data harvesting module using Actor’s ORCID ID. |
| **Alternative Flow \- Dual-Role First-Time Sync** | **@Step 5** If Actor is a Faculty Administrator logging in for the first time with an optional ORCID provided, System shall trigger the automated data harvesting module.  |
| **Exception Flow \- Invalid Credentials** | **@Step 3** If the email or password does not match the database records, System shall display an “Invalid email or password” error message and prevent authentication. |
| **Exception Flow \- Unauthorized Access (Pending Status)** | **@Step 3** If the account status is still Pending. System shall deny access and inform Actor that the account is awaiting administrative approval. |

### **UC-4 reset password**

| Description | The system allows users to recover access to their account by requesting a password reset link via their registered institutional email address.  |
| :---- | :---- |
| **Actor(s)** | ACADEMIC STAFF, FACULTY ADMINISTRATOR |
| **Triggering Event** | Actor clicks the “Forgot Password” link on the login interface.  |
| **Pre-condition** | Actor has an existing registered account in the system. Actor has access to their institutional email account.  |
| **Post-condition** | Actor’s password is successfully updated in the database.  Actor can log in using the new credentials.  |
| **Flow of Events** | Actor clicks the “Forgot Password” button. Actor enters their registered institutional email address.  System verifies that the email address exists in the database.  System generates a unique, time-sensitive reset token.  System triggers UC-5 to send a password reset email containing the secure link to Actor. Actor clicks the link provided in the email.  Actor enters a new password and confirms it. System validates that both password entries match.  System updates the encrypted password in the database. System displays a success message and redirects Actor to the login page.  |
| **Alternative Flow \- Direct Reset from Account Settings** | **@Step 1** If Actor is already logged in and wishes to change their password: Actor opens “Account Settings” from the persistent sidebar. Actor enters their current password and new password. System validates the current password and updates the record. The same page also lets Actor end the current session. |
| **Exception Flow \- Email Not Found** | **@Step 3** If the entered email address is not found in the database, System shall display an error message stating "Email address not recognized" and prevents the reset process. |
| **Exception Flow \- Password Mismatch** | **@Step 8** If the new password and confirmation password do not match, System shall prompt Actor to re-enter the passwords to ensure consistency.  |
| **Exception Flow \- Expired Token** | **@Step 6** If Actor clicks the link after the time limit has expired, System shall inform Actor that the link is no longer valid and prompts them to request a new one.  |
| **Exception Flow \- Reset Email Failure** | **@Step 5** Temporary SMTP/network failures are retried as defined in UC-5. If dispatch ultimately fails, the API returns HTTP 503 with a retryable user action instead of `reset_email_sent`, persists the failed notification log, and revokes this request's token. The form displays the error and permits another request. |

### **UC-5 send notification email**

| Description | The system provides an automated communication service to inform users of critical account activities, including registration outcomes and password reset requests.  |
| :---- | :---- |
| **Actor(s)** | None |
| **Triggering Event** | A system event occurs that requires user notification (e.g., UC-2 account approval/rejection or UC-4 password reset request).  |
| **Pre-condition** | A system trigger has been activated by a related functional module.   The target user has a valid institutional email address stored in the database.  |
| **Post-condition** | The mail server accepts the notification for delivery. Acceptance does not establish inbox receipt. |
| **Flow of Events** | System identifies a trigger event from a related module (e.g., account activation or password reset).  System retrieves the corresponding email template based on the event type.   System fetches the recipient's institutional email address and full name from the database.   System populates the email template with specific dynamic data (e.g., approval status or a secure reset link).   System dispatches the notification email via the system mail server. |
| **Alternative Flow- Registration Outcome Notification**  | **@Step 1** If triggered by UC-2, System shall generate a notification specifying whether the registration was "Approved" or "Rejected". |
| **Alternative Flow \- Password Recovery Notification**  | **@Step 1** If triggered by UC-4, System shall generate a notification containing a unique, time-sensitive token link for secure password updates**.** |
| **Exception Flow \- Email Delivery Failure** | **@Step 5** The existing asynchronous SMTP dispatch retries temporary 4xx responses, network disconnections and timeouts after a fixed one-second interval, up to two retries (three attempts total). Each entire attempt has a five-second deadline. Permanent 5xx, invalid configuration and unsupported TLS errors stop without retry. One notification log stores final delivery state, retry count and sanitized failure type/code. These bounded retries run within the original request; process-restart recovery and deferred email jobs are not implemented. Registration approval/rejection remains effective even if its notification ultimately fails; password-reset failure follows UC-4's HTTP 503 flow. |

### **UC-6 access role-based dashboard**

| Description | The system provides a customized user interface based on Actor’s portfolio. The interface consists of a persistent sidebar for module switching and a central dashboard providing a strategic overview of authorized modules.  |
| :---- | :---- |
| **Actor(s)** | FACULTY ADMINISTRATOR |
| **Triggering Event** | Actor successfully authenticates via the secure login interface. |
| **Pre-condition** | Actor is logged into the system.  Actor has a valid role and portfolio assigned in the database. |
| **Post-condition** | Actor is granted access to the specific functional modules defined by their portfolio.  Unauthorized modules are restricted from Actor's view.  |
| **Flow of Events** | Actor completes the authentication process.  System retrieves Actor's role, portfolio, and dual-role status from the database.  System renders the global layout: System populates sidebar links for authorized modules (e.g., Gap Analytics, Course Mapping). System displays a global search bar and a switch view toggle for dual-role users on header. System directs an administrator to the Dashboard Overview, which displays coverage of canonical expertise tags by department and the staff behind them, without requiring an external benchmark run. It does not replace specific tags with their broader parent labels or interpret frequency as a staffing gap. |
| **Alternative Flow \- Dual-Role View Switching** | **@Step 4** If Actor  is in Admin View and selects "Switch to Staff View," System renders the Expertise Management Portal for personal profile management. |
| **Alternative Flow \- Return to Admin View**  | **@Step 4** If Actor is in Staff View and selects "Switch to Admin View," System returns to the last visited administrator page in the current session, or Dashboard when none has been visited.  |
| **Exception Flow \- Unauthorized Module Request** | **@Step 4** If Actor attempts to manually access a URL for a module outside their portfolio, System shall redirect Actor back to their designated dashboard and display a permission error.  |

### **UC-7 consult staff profiles**

| Description | The system allows administrators to identify academic staff via two pathways: a Global Header Search for quick queries and a Dedicated Staff Profiles Page for comprehensive directory browsing and multi-category filtering.  |
| :---- | :---- |
| **Actor(s)** | FACULTY ADMINISTRATOR |
| **Triggering Event** | Actor clicks the "Staff Profiles" link in the sidebar or the search bar in the global header.  |
| **Pre-condition** | Actor is logged into the system.  Academic staff profiles have been processed and stored in the Expertise Knowledge Database.  |
| **Post-condition** | Actor successfully views the comprehensive expertise profile and distilled research tags of the selected academic staff member.  |
| **Flow of Events** | Actor clicks the Staff Profiles link in the navigation sidebar. System navigates to a dedicated page displaying the faculty-wide staff directory; department is a search filter rather than an authorization boundary so cross-department expertise remains discoverable. Actor applies advanced filters to narrow results by Normalized Expertise Tags or department. System applies the authorized scope and filters in SQL and displays a deterministic, paginated set of matching academic staff cards with the total result count. The shared card layout is used in Individual, Department, and Expertise Cluster views and displays department, email, and phone number as separate contact rows. Cards prioritize the three strongest expertise areas instead of presenting every tag with equal visual weight. Actor clicks View Profile to inspect a ranked expertise overview; lower-priority areas remain available in a collapsible, readable list. Actor clicks View One-page CV to generate and open a default PDF snapshot in a new browser tab when exportable profile data exists. System disables CV generation and explains why when the profile has no expertise tags, publications, or academic-background records. |
| **Alternative Flow \- Global Header Search** | **@Step 1** If Actor clicks the integrated search bar in the global header from any page: Actor selects a search category such as Name, Expertise, Publication, or Department from the dropdown. Actor enters keywords and System displays a real-time list of matching staff cards.  Actor selects a specific profile from the results.  System proceeds to Step 6 of the Main Flow to render the full profile.  |
| **Exception Flow \- No Search Term Provided** | **@Step 4** If Actor initiates a search without entering any keyword in the input field, System shall prompt Actor to provide a search term before executing the query.  |
| **Exception Flow \- Zero Matches Found**  | **@Step 5** If no academic staff profiles match Actor's search terms or filter selection:  System shall display a "No matching profiles found" message.   System shall prompt Actor to modify the search criteria or clear the filters.  |

### **UC-8 generate expertise profiles**

| Description | The system automatically harvests publication metadata from external sources and applies a hybrid NLP and LLM pipeline to distill raw text into normalized expertise tags.  |
| :---- | :---- |
| **Actor(s)** | EXTERNAL ACADEMIC DATABASES |
| **Triggering Event** | System detects the first successful login of an approved academic staff member or initiates a scheduled quarterly synchronization.  |
| **Pre-condition** | Academic staff member has a verified 16-digit ORCID ID stored in the system.  Secure connection to ORCID and OpenAlex REST APIs is established.   |
| **Post-condition** | AI-generated normalized expertise tags are successfully stored in the centralized Expertise Knowledge Database.  |
| **Flow of Events** | System creates and commits a durable synchronization job, then enqueues it for Celery processing. The worker resolves the stored ORCID to an OpenAlex author (or reuses the cached author ID), retrieves author works through basic paging (100 per page, default cap 1,000), normalizes and deduplicates DOIs, and reconstructs available abstracts. It persists new publication metadata and processes up to 30 newest saved nonempty abstracts whose current content has not completed NLP using SciBERT candidate extraction and batched LLM normalization. Final labels are embedded and persisted with paper-specific source phrases, literal abstract excerpts, input fingerprints and processing versions. Each paper must retain its identity through normalization; invalid or foreign evidence fails the job. The UI polls durable progress and terminal status. |
| **Alternative Flow** | If no OpenAlex author is resolved, the worker uses ORCID DOIs to retrieve OpenAlex works. Existing DOI records are skipped during insertion. NLP completion is tracked per abstract, independently of user-level tags. No new DOI and no pending abstract produces a no-new-data result without model calls. Pending/failed/deferred abstracts use the same batched path as new abstracts; see `docs/NLP_UPDATE_WORKFLOW.md`. |
| **Exception Flow \- Abstract Retrieval Failure**  | **@Step 3** If OpenAlex does not contain the abstract text for a specific DOI, System flags the entry and triggers UC-9 to allow the staff member to manually supplement the data. |
| **Exception Flow \- API Connection Timeout**  | **@Step 2** If the external academic database fails to respond, System logs the error and schedules a retry attempt after a predefined interval.  |


### **UC-9 supplement abstract**

| Description | The system allows academic staff members to manually provide publication abstracts when the automated harvesting process fails to retrieve them from external databases, ensuring that the NLP pipeline can generate a complete expertise profile.  |
| :---- | :---- |
| **Actor(s)** | ACADEMIC STAFF |
| **Triggering Event** | Actor identifies a publication record with a "Missing Abstract" status in their profile portal. |
| **Pre-condition** | Actor is logged into the Expertise Management Portal.  The automated harvesting process has identified one or more publications without accessible abstracts in OpenAlex.  |
| **Post-condition** | The abstract is saved. Changed text becomes pending internally; the page does not display a per-paper Processed/Pending field. After Generate Expertise Tags (or ordinary Sync), the durable job reports the outcome and successful NLP persists normalized tags and evidence. |
| **Flow of Events** | Actor navigates to the publication management section of the Expertise Management Portal.  System displays synced publication records and flags entries missing abstract metadata.  Actor selects a flagged publication to open the supplement interface.  Actor pastes the abstract text into the provided input field.  Actor saves the entry. System validates and stores the abstract without running NLP. Actor may save/edit several abstracts, then selects Generate Expertise Tags to queue pending abstracts through the existing durable SyncJob/Celery workflow. The interface polls progress and reports actual success, no change, deferred count or failure. Identical/whitespace-only edits retain completion; title changes do not trigger NLP. Editing during an active job is rejected.  |
| **Alternative Flow \- Edit Abstract** | Actor opens Edit abstract for an available abstract, edits the prefilled text, and saves it through the same text endpoint. Both Supplement abstract and Edit abstract accept pasted text only; the page has no PDF/DOCX upload control. |
| **Exception Flow \- Insufficient Text Length**  | **@Step 6** If the provided text is too short for meaningful NLP extraction, System shall prompt Actor to provide a more comprehensive abstract to ensure profiling accuracy.  |

### **UC-10 input academic background**

| Description | The system allows academic staff members to manually input and manage their professional history, including administrative roles, awards, and educational qualifications that are not captured through automated metadata harvesting.  |
| :---- | :---- |
| **Actor(s)** | ACADEMIC STAFF |
| **Triggering Event** | Actor navigates to the "Academic Background" section within the Expertise Management Portal.  |
| **Pre-condition** | Actor is logged into the Expertise Management Portal with an active account.  Actor with dual-role is in the "Staff View" interface.  |
| **Post-condition** | The validated academic and administrative records are successfully stored in the Expertise Knowledge Database and integrated into the user's profile.  |
| **Flow of Events** | Actor accesses the Expertise Management Portal.  Actor selects the specific category for input, such as Administrative Roles, Awards, or Education.  System displays the relevant input forms for the selected category.  Actor enters the required details, including titles, dates, and descriptions of their professional achievements.  Actor clicks the "Save" or "Update" button.  System validates the input data for completeness and correct formatting.  System stores the encrypted records in the Expertise Knowledge Database.  System updates Actor’s expertise profile to reflect the newly added background information.  |
| **Alternative Flow \- Editing Existing Records**  | **@Step 3** If Actor chooses to modify an existing record:  System retrieves the existing data and populates the form.  Actor modifies the necessary fields. System proceeds to Step 5 of the Main Flow.  |
| **Exception Flow\- Missing Mandatory Fields**  | **@Step 6** If the category or title is missing, System highlights the empty fields and prevents submission. Start and end dates are optional independently. Lists and PDF/DOCX snapshots show a complete date range when both exist, start–Present for an open period, Until end for an end-only period, and no date when both are absent. A single-date award shows only its recorded date. |
| **Exception Flow \- Date Validation Error**  | **@Step 6** When both dates are present and the end date precedes the start date, System identifies the chronological inconsistency and requests a correction before saving. |

### **UC-11 refine expertise tags**

| Description | The system provides an interactive interface for academic staff members to review, validate, and adjust the expertise tags generated by the AI pipeline to ensure the profile accurately reflects their actual research specialization.  |
| :---- | :---- |
| **Actor(s)** | ACADEMIC STAFF |
| **Triggering Event** | Actor navigates to the expertise profile section of the Expertise Management Portal.  |
| **Pre-condition** | Actor is logged into the Expertise Management Portal.  The automated profiling module (UC-8) has successfully generated a baseline set of expertise tags based on publication metadata.  |
| **Post-condition** | The validated and refined expertise tags are updated in the Expertise Knowledge Database and are made available for institutional mapping and analytics.  |
| **Flow of Events** | Actor navigates to the Expertise Profile section. System retrieves the current normalized expertise tags. Actor expands Source publications to review Supporting keywords (SciBERT) and Supporting abstract excerpts. Source titles and Publications & Abstracts titles open the corresponding OpenAlex work in a new tab when a valid stored work ID exists; otherwise titles are plain text. Paper pages retain their tag associations without per-tag freshness suffixes. Custom tags need no publication source. Actor stages removal or confirmation, then clicks Save changes. System saves the refined set, retaining at least one tag. |
| **Alternative Flow \- Adding Custom Tags**  | **@Step 4** If Actor identifies missing expertise domains that the AI pipeline failed to extract from the available abstracts: Actor enters a label and clicks Add to stage it, then Save changes. The backend reuses a case-insensitively matching canonical label or creates a label with an embedding. The staff-added link is confirmed. No real-time suggestions or LLM normalization are implemented for manual additions. |
| **Exception Flow \- Minimum Tag Requirement**  | **@Step 6** If Actor attempts to save a profile with zero expertise tags:  System identifies that the profile contains no expertise data points. System displays a warning message stating that a profile requires at least one tag for institutional visibility.  System prevents the update and prompts Actor to select or add at least one relevant expertise domain.  |

### **UC-12 trigger expertise sync**

| Description | The system allows academic staff and faculty administrators to manually initiate a synchronization process that harvests the latest publication metadata from external databases to update expertise profiles  |
| :---- | :---- |
| **Actor(s)** | ACADEMIC STAFF, FACULTY ADMINISTRATOR |
| **Triggering Event** | Actor clicks the manual update trigger or synchronization button within their respective management portal or dashboard.  |
| **Pre-condition** | Actor is successfully logged into the ExpertiseInsight system.  Target academic staff profiles have valid ORCID IDs associated with their accounts.  |
| **Post-condition** | The Expertise Knowledge Database is updated with the most recent publication records and AI-generated expertise tags.  |
| **Flow of Events** | Actor accesses the synchronization interface. Actor selects the option to manually trigger an expertise data update.  System identifies the target profile(s) for synchronization based on Actor’s selection or portfolio permissions.  System initiates a connection to the ORCID and OpenAlex APIs to check for new publication metadata.  System triggers the automated profiling pipeline (UC-8) to harvest DOIs and reconstruct abstracts.  System processes only nonempty pending abstracts through NLP and LLM modules; successfully processed unchanged abstracts are skipped, including those completed by Generate Expertise Tags. Each required batch must succeed, and capped runs report remaining pending abstracts.  System updates the Expertise Knowledge Database and notifies Actor of the successful synchronization.  |
| **Alternative Flow \- Automated Quarterly Sync**  | **@Step 1** System automatically triggers the synchronization process every three months without manual intervention to ensure institutional data remains current.  |
| **Alternative Flow \- Lost Delivery or Worker Crash** | Celery Beat scans recoverable jobs every minute after a two-minute dispatch grace period. Lost queued deliveries are republished with the original job ID. A running job is requeued only when its PostgreSQL execution lock is available; a live worker is never replaced based on elapsed time. Up to two crash restarts and two transient-provider retries are persisted per job. Further crashes produce a visible failed result and release the profile for a new submission. Broker failure during recovery keeps the job queued for a later scan. Recovery resumes when PostgreSQL, Redis, Beat and a worker are available; a live hung process requires operator intervention. |
| **Exception Flow \- No New Data Identified**  | **@Step 4** If the external databases indicate that no new publications have been added since the last synchronization:  System terminates the harvesting process.  System informs Actor that the expertise profile is already up to date.  |
| **Exception Flow \- API Connection Failure**  | **@Step 4** Retryable provider failures retain the same queued job during up to two Celery retries (30/60-second backoff), keeping profile edits and duplicate submissions blocked. HTTP failures other than 408, 429 or 5xx are terminal. Exhausted retries or failure to publish a retry persist a failed result for the Actor; a later manual retry creates a new job. Successful no-new-data checks are terminal successes. |

#### Concurrent writes across UC-8, UC-9, UC-11 and UC-12

2026-12-03 clarification: invalid LLM JSON or publication evidence is a terminal
NLP failure, preserving the pending abstract and rolling back the job's results.
It is not automatically retried as a transient connection failure. The user may
start a new job after correcting the cause. Thinking/JSON/reference-ID experiments
are isolated evaluation workflows and do not change current production defaults.

Manual additions and AI-generated shared tags lock the complete normalized label set in a consistent order before lookup/creation. Concurrent users reuse the same canonical tag (including case variants) while retaining separate profile links. Existing tag spelling, metadata and embeddings are preserved. Locks last until commit or rollback; different labels do not share a lock.

Tag refinements and text/upload abstract saves hold the same per-user PostgreSQL NO KEY UPDATE lock as sync submission from the active-job check through save/rollback. If editing acquires the lock first, submission waits for the saved input; if submission acquires it first, editing returns HTTP 409 with the active job ID. Queued/running jobs block edits; succeeded/no-new-data/failed jobs allow them. A running worker's uncommitted foreign-key inserts do not delay this conflict response.

### **UC-13 input course/grant specifications**

| Description | The system provides an interface for faculty administrators to manually enter natural language descriptions or upload documents representing course syllabi or research grant calls to facilitate automated expertise matching. |
| :---- | :---- |
| **Actor(s)** | HEAD OF DEPARTMENT, DEPUTY DEAN (UG/PG), DEPUTY DEAN (RESEARCH) |
| **Triggering Event** | Actor navigates to the Course Mapping or Research Grant Mapping module. |
| **Pre-condition** | Actor is logged into the Strategic Dashboard with an authorized portfolio.  The Expertise Knowledge Database is populated with processed staff profiles.  |
| **Post-condition** | The specifications are successfully ingested and prepared for the semantic matching process.  |
| **Flow of Events** | Actor selects the Course Mapping or Research Grant Mapping module.  System displays the specification input interface featuring a text entry area and a file upload zone.  Actor enters the natural language description of the requirement into the text area.  Actor clicks the submit button to initiate processing.  System validates the input data for sufficient text volume.  System stores the requirement temporarily and triggers the semantic matching module to begin the expertise comparison  |
| **Alternative Flow \- File Upload** | **@Step 3** If Actor chooses to provide requirements via a document: Actor selects and uploads a PDF or Word file containing the syllabus or grant call. System deterministically removes repeated page furniture, detects reviewable sections with a paragraph fallback for unfamiliar structures, and displays the extracted source text. Actor includes or excludes sections before ingestion. System creates token-bounded overlapping chunks, embeds them in a batch, preserves their source provenance, and proceeds to Step 4 of the Main Flow. |
| **Exception Flow\- Missing Specifications**  | **@Step 5** If Actor attempts to submit the form without entering text or uploading a file:  System identifies the empty input fields.  System displays a validation error message and prompts Actor to provide the necessary specifications.  |
| **Exception Flow \- Excessive Analytical Content** | **@Step 3** If selected source text exceeds 4,500 model tokens or produces more than 24 chunks, System prevents ingestion and asks Actor to exclude administrative or less relevant sections. System does not silently truncate the document. |

### **UC-14 match expertise with specifications**

| Description | The system performs semantic matching between the provided course or grant specifications and the institutional expertise database to generate a ranked list of the most suitable academic staff members based on direct and latent relevance. |
| :---- | :---- |
| **Actor(s)** | HEAD OF DEPARTMENT, DEPUTY DEAN (UG/PG), DEPUTY DEAN (RESEARCH) |
| **Triggering Event** | Actor initiates the matching process after providing natural language specifications or uploading a document. |
| **Pre-condition** | Actor is logged in and authorized to access the mapping module based on their portfolio.  Course or grant specifications have been successfully ingested and vectorized.  The Expertise Knowledge Database contains processed faculty profiles with pre-computed embeddings.  |
| **Post-condition** | A ranked matching report is displayed to Actor, detailing recommended staff members and analysis results to support evidence-based resource allocation. |
| **Flow of Events** | System receives the natural language requirement vectors generated from the input course or grant specifications.  System retrieves pre-computed academic staff expertise vectors from the Expertise Knowledge Database.  System calculates the Cosine Similarity between the requirement vectors and staff expertise vectors to determine direct semantic relevance.  System executes the Spreading Activation algorithm on the domain-specific knowledge graph to identify latent experts who possess knowledge in related or foundational fields.  System computes a weighted comprehensive score by aggregating the direct similarity and diffusion activation scores.  System sorts eligible academic staff in descending order based on the final comprehensive weighted score.  System renders the ranked list on the Strategic Dashboard, displaying the staff name, department affiliation, and matching score for administrative decision-making.  |
| **Alternative Flow\- Cross-Department Discovery** | **@Step 3** If the primary department lacks sufficient staff, System identifies "upskilled" or "reskilled" experts from other departments who possess the required technical capabilities to resolve staffing gaps. |
| **Exception Flow\- Insufficient Expertise Match**  | **@Step 3** If no expertise profiles in the database meet the minimum semantic proximity threshold, System displays a message indicating that no suitable matches were identified for the given specifications. |

### **UC-15 view global benchmarking**

| Description | The system allows faculty administrators to review how strongly current internal capability clusters cover prominent computer-science topics in OpenAlex. The result is decision-support evidence for programme planning, staff development, recruitment discussion, and collaboration, not an automatic institutional-gap or emerging-trend claim. |
| :---- | :---- |
| **Actor(s)** | FACULTY MANAGER, HEAD OF DEPARTMENT, DEPUTY DEAN (UG/PG) |
| **Triggering Event** | Actor selects the global benchmarking option within the Gap Analytics module of the Strategic Dashboard.  |
| **Pre-condition** | Actor is logged into the system with an authorized administrative portfolio. Internal faculty expertise centroids have been established by constructing one normalized vector per eligible active staff profile from equally weighted retained expertise-tag links, then applying deterministic K-Means clustering. Connection to the OpenAlex REST API is available. |
| **Post-condition** | Actor views an interactive current-topic coverage comparison in a full report page with OpenAlex topic provenance, research-output counts, nearest internal clusters, raw semantic distances, and directly visible method details. The five most recent global reports remain available from the benchmarking page. |
| **Flow of Events** | Actor accesses the Gap Analytics module. System constructs one equal-weight mean expertise vector per eligible staff member so each clustering observation represents institutional capacity rather than a standalone vocabulary tag. Actor initiates the global topic coverage analysis. System keeps Actor on the benchmarking page, displays an explicit processing state, disables both benchmark actions, rejects a concurrent global or peer run, and limits the faculty to five completed global runs per local calendar day by default. System resolves the official OpenAlex Computer Science field and its subfields. For each subfield, System selects the two primary topics with the highest current count of articles, reviews, books, and book chapters. System embeds each topic name and description using the configured embedding model and calculates `1 - max cosine similarity` to the internal staff-cluster centroids. After the report is fully persisted, System navigates the current browser tab to the report page and presents weaker-coverage evidence first while retaining every selected topic, its OpenAlex ID, subfield, source count, update date, nearest internal cluster, and pending administrator-review status. System applies dimensionality reduction for the exploratory visualization and stores the retrieval and formula inputs needed to audit the run. No LLM executive summary is generated for UC-15. |
| **Alternative Flow\- Administrative Interpretation** | **@Step 5** Actor sorts evidence by weaker coverage, stronger coverage, or computer-science subfield and interprets it alongside programme priorities, staff workload, development opportunities, recruitment plans, and collaboration options. System does not convert semantic distance into an automatic staffing decision. |
| **Exception Flow\- API Connection Timeout**  | **@Step 3** If OpenAlex fails to respond after bounded retries, System returns a service-unavailable error. Previously persisted global runs remain available to the combined-analysis workflow, but the failed request does not fabricate or silently reuse current data. |
| **Exception Flow \- Insufficient Internal Data**  | **@Step 4** If System cannot identify sufficient internal expertise clusters to perform a comparison, it prompts Actor to trigger a manual expertise sync to populate the database.  |

### **UC-16 create peer curriculum overview**

| Description | The system allows faculty administrators to extract and review academic curriculum content from peer-university PDF or Word files. It provides a source overview only and does not compare passages with staff, classify coverage, or claim an institutional gap. |
| :---- | :---- |
| **Actor(s)** | FACULTY MANAGER, HEAD OF DEPARTMENT, DEPUTY DEAN (UG/PG) |
| **Triggering Event** | Actor selects the Peer Curriculum Overview function within the benchmarking module. |
| **Pre-condition** | Actor is logged into the system with an authorized administrative portfolio and has permission to use the uploaded curriculum documents. |
| **Post-condition** | The selected academic headings, exact source excerpts, filenames, and extraction provenance are persisted in a full-page overview. During processing Actor remains on the benchmarking page; after completion the current tab navigates to the overview. The five most recent Peer overviews remain available. No Peer result is added to Gap Analytics. |
| **Flow of Events** | Actor uploads up to eight validated PDF or Word files. System removes repeated page furniture, detects reviewable sections with a paragraph fallback, and automatically excludes obvious term dates, examination logistics, marks, question-count instructions, and bare website/reference sections. System displays the remaining and excluded source sections grouped by file. Actor may deselect additional irrelevant sections but cannot re-enable server-excluded administrative sections. Actor creates the overview. System persists each selected section as descriptive source evidence and displays its filename, heading, and excerpt. System does not run embeddings, retrieve a closest staff member or cluster, assign a coverage classification, create a projection, or ask an LLM to synthesize the content. |
| **Alternative Flow \- Multi-Document Overview** | **@Step 1** If Actor uploads multiple files, System preserves each file's identity and sections in one overview; it does not pretend that the collection is a statistically representative peer baseline. |
| **Alternative Flow \- Single-Module Syllabus** | **@Step 2** If the selected material appears to cover one course, System warns that the result describes only that material. The file can still be saved as an overview, but it cannot support a claim about the whole institution. |
| **Alternative Flow \- Manual Evidence Review** | **@Step 3** Actor reviews exact source text and removes extraction noise or content outside the intended academic scope before saving. |
| **Exception Flow \- Invalid File Format** | **@Step 1** If an uploaded document is unsupported or corrupted, System displays an error and prompts Actor to provide a valid PDF or Word file. |
| **Exception Flow \- Extraction Failure** | **@Step 2** If System cannot identify meaningful text, it notifies Actor that scanned-image OCR is not supported and suggests a text-based curriculum, course catalogue, or programme report. |
| **Exception Flow \- Upload or Selection Limit** | **@Step 1/3** If Actor selects more than eight files, any file exceeds 10 MiB, the combined request exceeds 25 MiB, or selected source text exceeds the configured bounded representation, System prevents creation and asks Actor to reduce the collection or selection. It does not silently truncate the overview. |

### **UC-17 view gap analysis**

| Description | The system prioritizes current prominent OpenAlex Computer Science topics whose semantic coverage is weaker against internal capability clusters. Peer curriculum overviews are descriptive and are not included in the calculation. |
| :---- | :---- |
| **Actor(s)** | FACULTY MANAGER, HEAD OF DEPARTMENT, DEPUTY DEAN (UG/PG) |
| **Triggering Event** | Actor selects the generate Gap Analysis report option. |
| **Pre-condition** | Actor is logged into the system with an authorized administrative portfolio, internal faculty clusters have been established, and at least one Global benchmark report has been saved. |
| **Post-condition** | Actor views a Global-only review queue for administrator validation. It supports discussion but does not prove a staffing or curriculum gap. The response records the Global run used and explicitly states that Peer overview evidence is excluded pending a validated course-level alignment method. |
| **Flow of Events** | Actor enters Gap Analytics. System explains that each generation uses the newest retained Global report available at click time. Actor generates the report. System records that Global report's identifier and creation time. System assigns relative review priority from the ordering of distinct raw coverage distances, with Global weight `1.0` and Peer weight `0.0`, while preserving topic provenance, nearest internal cluster evidence, raw distance, and review status. An LLM may explain the deterministic Global evidence but cannot change scores or introduce Peer claims. The priority determines review order only and is not a probability or gap-severity score. An already open response is a snapshot; Actor generates again after a newer Global report is saved. |
| **Alternative Flow \- Source-Specific Review** | **@Step 1** Actor may open Global reports or Peer curriculum overviews separately. The Peer view remains a source-content overview and is not silently converted into Gap evidence. |
| **Alternative Flow \- Future Peer Alignment** | **@Step 3** A future version may compare administrator-confirmed course/module title-and-description units with internal capability clusters only after faculty-labelled validation establishes an acceptable unit of analysis and interpretation. Stakeholders must then decide whether Global and Peer results remain side by side or receive an explicit combined weighting. This behavior is proposed, not implemented. |
| **Exception Flow \- Missing Global Data** | **@Step 2** If no Global benchmark exists, System prevents report generation and prompts Actor to run Global Topic Coverage. A Peer overview alone cannot satisfy this pre-condition. |
| **Exception Flow \- Narrative Generation Failure** | **@Step 4** If optional LLM synthesis fails, System still displays the deterministic Global evidence, formula, source run, and interpretation boundary. |

### **UC-18 export customized CV**

| Description | The system allows academic staff to select specific professional achievements to generate a concise one-page expertise snapshot. Faculty administrators may also generate a default one-page CV for an academic staff member from the authorized staff directory.  |
| :---- | :---- |
| **Actor(s)** | ACADEMIC STAFF, FACULTY ADMINISTRATOR |
| **Triggering Event** | Actor selects the "Export Snapshot" option within the Expertise Management Portal.  |
| **Pre-condition** | Actor is logged into the Expertise Management Portal.  Actor has a validated expertise profile containing AI-generated tags and publication history.  |
| **Post-condition** | A customized one-page CV is successfully generated. The administrator preview opens in a new browser tab; the academic staff export remains available in the selected format. |
| **Flow of Events** | Actor accesses the profile export interface within the Expertise Management Portal.  System retrieves and displays the Actor's categorized professional data, including normalized expertise tags, publications, and administrative records.  Actor selects the specific expertise tags and technical skills to be prioritized in the snapshot.  Actor filters and selects publications or academic backgrounds to be included based on the application type.  Actor selects the desired export format such as PDF or Word.  Actor clicks the Generate button to initiate the distillation process. System assembles the selected data points into a standardized one-page template.  System initiates the file download process to Actor's device.  |
| **Alternative Flow \- Default Template Export**  | **@Step 3** If Actor chooses to use the default settings, the system shall automatically populate the one-page snapshot with the top-ranked expertise tags and the most recent publications before proceeding to Step 6\.  |
| **Alternative Flow \- Administrator Staff Export** | **@Step 1** A Faculty Administrator clicks View One-page CV on an Academic Staff card. System verifies administrator authorization and staff eligibility, then generates the target staff member's default PDF snapshot using stored expertise, publication, and academic-background data and opens it in a new browser tab for review. |
| **Exception Flow \- Data Selection Overload**  | **@Step 4** If the selected professional records exceed the space constraints of the one-page layout, the system shall display a warning and prompt Actor to refine the selection to ensure the snapshot remains concise.  |
| **Exception Flow \- Empty Profile Selection**  | **@Step 6** If Actor attempts to generate a CV without selecting any expertise tags or publications, the system shall prevent the export and prompt the Actor to include at least one data point.  |
| **Exception Flow \- Staff Profile Has No Exportable Data** | **@Step 1** If the selected staff member has no expertise tags, publications, or academic-background records, System disables View One-page CV and explains that profile data must be added or synchronized first. |


### UAT interface revision (2026-11-22)

UC-1 uses a department dropdown: Artificial Intelligence, Computer System &
Technology, Information System, Software Engineering, Multimedia Computing,
and Data Science. Password requirements appear as live bullets. Field failures,
including duplicate email/ORCID, appear under the relevant control.
UC-6 uses Dashboard with an always-visible staff-by-expertise-and-department table; only dual-role
accounts see My Academic Profile / Faculty Administration switching. Chart bars do not initiate an
operation. UC-7 removes decorative first-tag ranking emphasis. UC-18 aligns
selection mode, format and download controls. These interface changes await
manual UAT; analytical formulas and authorization scope are unchanged.

The 2026-11-22 follow-up removes redundant Dashboard headline metrics and Total.
Each department cell lists the actual staff included in the area's count (three
names initially, with expansion). The overview retains its signed-in access;
public professional names are included as confirmed by the user. Dual-role view
switching lives in the header and returns to the last visited page for that view
in the current mounted session; shared Account Settings stays open. Password
requirements use check/cross feedback in addition to color.

UC-9 follow-up: publications needing an abstract are listed first; the existing
publication-year order is preserved within missing/available groups. UC-11's
introductory text explicitly includes custom-tag creation; validation status is
shown once per tag. Profile history distinguishes new data from no-change runs
using both text and color and labels the timestamp Finished Time.

UC-7 search follow-up: All Fields uses case-insensitive substring matching across
name, department, canonical expertise labels, and publication title/venue/DOI.
Name and All Fields searches prioritize exact names, whole-word name matches,
name substrings, then other matches; ties use name and ID for stable pagination.
This is not a linguistic full-text search index. UC-9 additionally filters by
All Publications, Missing Abstract and Abstract Available with a result count.
Navigation follows profile maintenance then export for staff, and overview,
staff discovery, matching, benchmarking/gap analysis, then account administration
for administrators, retaining portfolio-based visibility.

UC-6 display follow-up (2026-11-22): Dashboard again includes two overview totals:
active academic staff (including dual-role staff) and distinct validated or
retained expertise tags across the full cohort. Info tips define
the counts; the chart still presents only the top 12 tags. The table heading
has additional spacing. UC-9/11 and dual-role switching retain their behavior
with smaller controls, publication titles and validation badges.

UC-6/11 presentation follow-up: the three Dashboard metric/chart information
buttons are removed; counting rules remain unchanged. Validated status appears
beside the tag name, while the action column retains only available actions.


### UC-8/9/12 incremental NLP correction (2026-12-02)

NLP exceptions are not skipped. Results and per-abstract completion markers are
committed together; failures retain saved input, expose retry/FAILED state and
do not claim completion. Saving and job submission share a per-user database
lock plus the existing active-job constraint. Detailed scenarios, API responses,
legacy-data catch-up and report changes: [NLP workflow](docs/NLP_UPDATE_WORKFLOW.md).

### UC-8/9/11/12 publication evidence (2026-12-02)

Production normalization preserves paper identities within bounded batches and
validates each returned ID, phrase and literal excerpt. Successful recomputation
replaces evidence only for processed papers. Shared tags retain other papers'
support; unsupported previously evidenced unvalidated AI links are retired,
while human-confirmed/custom/legacy tags are preserved. Explicit removals persist
as user-specific dismissals; manual re-addition restores a custom validated tag.
Evidence, completion and job results commit together. Old pipeline versions need
one bounded catch-up. See `docs/NLP_UPDATE_WORKFLOW.md` for the full rules and
`backend/evaluation/reports/history/tag_evidence_20261202.md` for scenario verification.

### UAT visual and terminology revision (2026-12-03)

Runtime model revision (2026-12-13): UC-8/9/12 publication normalization uses
Gemini 3.8 Flash with low Thinking, indexed JSON evidence and up to eight
concurrent batches per job. UC-14's optional explanation shares Gemini low.
The existing job workflow and 30-publication limit remain. Changing the NLP
profile produces a new processing version; existing abstracts may be processed
again on a subsequent bounded job without deleting user-confirmed tags.
Report revisions: NLP Implementation, Model Selection and Evaluation.

UC-6: the staff expertise table uses a neutral grey-blue row-heading column
and plain, vertically spaced staff names, with the existing expansion control.
UC-7: the search scope is a concise input placeholder. Header search results
separate department and email with layout spacing and retain the email's casing.
UC-7/9 share a styled single-select popup with arrow-key navigation, Enter
selection, Escape dismissal, type-ahead, and labelled options.
UC-7/12 call the external publication and expertise refresh **Sync Publications
& Expertise**; UC-9 calls pending-abstract NLP **Generate Expertise Tags**.
UC-11 still saves manual refinement with **Save changes**. These operations keep
the existing API and durable job workflow.
UC-7/18: a completely empty staff card displays the CV unavailability reason
beside its disabled preview action. Publications or academic background alone
remain sufficient; expertise tags are not mandatory.
UC-14: report section headings are larger; PDF metadata uses separate lines,
staff names are batch-loaded for export, filenames and PDF document titles are
descriptive, and table headings repeat across pages. Overall Match has a bar
on the existing 0-to-1 scale. The popup tooltip and printed score guide explain
best-tag cosine similarity, one-hop spreading activation,
and the unchanged 70/30 combination. Scores remain ranking measures.

Report revision: update 4.3.2 (UC-6/7), 4.3.3 (UC-9), 4.3.4 (UC-11/12),
4.3.5 (UC-14), 4.3.7 (UC-18), and corresponding screenshots in 5.3.2.1,
5.3.2.3–5.3.2.4, 5.3.3.1, 5.3.3.3, and the two 5.3.3.6 mapping subsections.
The report DOCX is left unchanged pending replacement of those screenshots.

Verification for this revision: frontend production build passed; six focused
mapping/export tests passed across targeted runs. Desktop Chrome previews used
synthetic data to inspect profile typography and history, CSV import hierarchy,
header-search metadata, both styled filters, arrow-key/Enter selection,
publication filtering, empty-CV feedback, Dashboard staff expansion, and the
shared mapping-report dialog/score tooltip. Poppler-rendered PDF samples covered
long names and a 30-entry multipage report; the first-page table flow, repeated
headers, spacing and score guide were visually inspected. Live external sync
and real-data API integration were not exercised by this UI review.


### Expertise origin and confirmation revision (2026-12-13)

UC-7/11: remove confidence percentages while preserving existing layout and
field groups. Origin displays System-generated or Staff-added, independent of
confirmation. Confirm stages a change; Pending save appears beside the tag name
and Undo confirmation remains in the action area until Save changes succeeds.
Saved confirmation replaces the button with
Confirmed in the same action area; confirmation does not rewrite origin.
Historical user_validated source values display as System-generated.

UC-8/9/12: generation and paper evidence no longer request or store LLM
self-scores. Changing the generation schema creates a new processing version;
old abstracts are caught up through the existing bounded sync path.
UC-14: Content Match is best-tag cosine without a self-score multiplier; the
70/30 combined formula and spreading component remain.
UC-15/17: valid retained tag embeddings contribute equally to staff vectors;
there is no self-score cutoff. UC-18: default tag selection keeps confirmed
labels preferred and sorts labels alphabetically. Saved analytical reports
retain their old values; new reports use the revised method.

Report updates: 4.3.2 (UC-7), 4.3.4 (UC-11), 4.3.5 (UC-14), 4.3.7 (UC-18),
NLP Implementation, Database Design, Internal Expertise Representation and
Evaluation. Replace affected UI screenshots and score formulas. The report DOCX
has not been rewritten; historical evaluation scores must remain dated.

Verification: 2026-12-13 targeted checks cover 157 distinct tests across
normalization, matching, internal/global coverage, profile ordering, export,
provider tooling and PostgreSQL tag/refinement/sync flows. Failed test
expectations were corrected and only affected checks repeated. Frontend
production build and `alembic check` passed. Migration e12c8b4a9f60 was applied
locally; before/after record digests excluding the removed field matched for
users, ORCID profiles, publications, abstracts, tag vocabulary, user links and
publication evidence. Browser acceptance is not included in these checks.

### Tag review clarity revision (2026-12-20)

UC-11: tag labels, recorded domains, categories and supporting keywords use word-initial
capitals for display; stored values and literal abstract excerpts retain their
original casing. Source-publication phrases are labelled Supporting keywords (SciBERT):
they support the normalized tag, rather than representing alternative labels
from which one was selected. A paper can support several tags; a tag can have
several source papers. Domain is an optional AI-assigned broad discipline,
Category is the optional immediate parent field, and neither uses an enforced
classification vocabulary. Empty domains are omitted rather than displayed as
Unclassified; the domain information control has been removed.

Internal freshness flags remain available to the processing workflow; the UI no
longer repeats Evidence needs refresh or Awaiting update on source cards or tag
chips. The per-paper Expertise Tags Processed/Pending field is removed. Users
start Generate Expertise Tags on Publications (or ordinary synchronization) to
process pending abstracts. Actual queue progress, remaining counts, errors and
terminal results remain in the existing synchronization dialog. Confirm and
Save changes do not run NLP or refresh evidence.
Inline editing/replacement of a tag is not implemented; existing removal and
manual addition remain available. Canonical tag rows are shared between users,
so a future personal edit must not rename the shared row or fabricate AI evidence.

Report updates: 4.3.4 (UC-11 flow and manual-add alternative) and 5.3.2.2
(Expertise Tag Refinement Page, Figure 29). Replace the affected screenshot and
explain supporting keywords, field hierarchy and stale evidence. The report
DOCX remains unchanged.

All on-screen publication records use PublicationDetails for the same title
typography and Venue/Year layout: Profile Overview/Recent Publications,
Publications & Abstracts, Export Portfolio Snapshot, Staff Directory and source
cards. Field names are bold, publication tags use a larger full-width row, and
Pending save has the same 24px height as the tag label line. Source records expose
venue and openalex_id; publication responses also expose openalex_id. These are
existing database columns, so no migration is needed. Missing or invalid work IDs
produce plain titles; valid IDs link to https://openalex.org/works/W… .

The Publications & Abstracts UI accepts text only for both supplementing and
editing. Its file input, upload action and associated state are removed. The
existing upload API is retained for compatibility and is not called by this page.
Report revisions also affect UC-9 in 4.3.3 and its page in 5.3.2.4, plus the
publication displays in Profile Overview, Export and Staff Profiles. No report
DOCX or screenshots were rewritten in this revision.

#### Current NLP-to-staff review lifecycle

1. First-login/manual/admin/quarterly synchronization harvests and stores
   publications. Existing records and staff-supplied abstracts are preserved.
   A missing abstract is supplied with pasted text; saving text alone runs no NLP.
2. Synchronization, or Generate Expertise Tags without harvesting, selects up to
   30 pending nonempty abstracts. Candidate words/phrases are extracted locally,
   lowercased and ranked using SciBERT similarity with a frequency adjustment.
   Up to 15 candidates per paper go to the LLM with its abstract context.
3. The LLM produces canonical expertise labels per paper and selects supporting
   candidates and original abstract snippets. Backend validation checks paper
   ownership of candidates and literal excerpts; it does not prove semantic
   correctness. Multiple candidates may support a label, and multiple papers
   may support the same label. Labels, embeddings, personal links, evidence and
   completion markers are committed together; failure does not save partial NLP.
4. Generated labels are already part of the personal profile before confirmation.
   Confirm stages human approval, Remove stages profile removal, and Add stages
   a personal label. Save changes persists them; at least one tag must remain.
   New manual labels get embeddings without LLM rewriting or invented sources.
5. Subsequent successful generation preserves confirmed and staff-added links.
   It replaces processed papers' evidence and may retire unsupported, unconfirmed
   AI links. Removed tag IDs are remembered per user and are not automatically
   restored. Explicitly adding the same label restores it. This is label identity
   matching, not semantic blocking of all possible synonyms.
6. Remove plus Add changes the staff expertise set, not the AI extraction for an
   individual paper. A differently named manual label does not inherit the removed
   tag's paper evidence. Existing paper tags can remain visible as excluded from
   the profile. Inline editing and manual paper-to-tag reassignment are not part
   of the current delivery scope.

Processing versions include model/provider and semantic processing settings, so
changing those settings can mark existing completion as old even without staff
edits. Real abstract edits also invalidate completion; whitespace-only edits do
not. Confirm, Remove and Add do not invalidate abstract completion. Backend
versioning behavior is unchanged by this UI revision.

Verification: seven focused React rendering checks and the final frontend build
passed. Three focused PostgreSQL cases passed for source metadata and human tag
retention/removal; the source case was rerun after exposing openalex_id in
PublicationOut and passed. Native Chrome screenshots covered the publication
list and refinement list. Dialog interaction could not be completed because
native click geometry failed; no live staff data was edited or NLP job started.
