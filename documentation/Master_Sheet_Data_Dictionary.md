Master Sheet Data Dictionary
Recommended fields, formats, validation and handling rules
Project: Urdu Register Digitization
Document status: Draft baseline — adapt to the actual register, institution, and approved Master Sheet.
Use this as a baseline. Keep existing approved columns where possible; map them to these definitions rather than rebuilding the sheet without review.
1. Recommended columns
Field
Requirement
Format
Example
Rule
Record_ID
Required
Text; unique, immutable
Example: UR-000001
Never reuse; do not encode sensitive personal details.
Register_ID
Required
Text; controlled list
REG-001
Identifies the physical register.
Register_Name
Required
Text
Birth Register
Use the official/local title.
Page_Number
Required
Text or integer
12
Preserve folio/side notation if applicable.
Entry_Number
Conditional
Text
Entry 08
Use exactly as shown in source.
Record_Date_Original
Recommended
Text
۱۲-۰۵-۱۳۷۸
Preserve original date string.
Record_Date_Normalized
Conditional
ISO date YYYY-MM-DD
1999-08-26
Only populate when confidently interpreted; document calendar basis.
Name_Urdu
As applicable
Unicode text
اصل اردو املا
Transcribe faithfully; do not normalize silently.
Name_Transliteration
Optional
Text
Romanized form
Keep separate from Urdu original.
Father_Name_Urdu
As applicable
Unicode text
اصل اردو املا
Use blank/unknown code consistently.
Address_Urdu
As applicable
Unicode text
اصل پتہ
Preserve source wording.
Details_Urdu
As applicable
Long text
اصل اندراج
Do not paraphrase source content.
Archive_ID
Required for scanned records
Text; valid archive reference
ARC-000012
Must match Document Archive.
Transcription_Status
Required
Controlled value
Pending / In Progress / Digitized
Use the workflow list below.
Verification_Status
Required
Controlled value
Under Review / Verified
Only reviewer can mark Verified.
Correction_Note
Conditional
Long text
Review note
Describe issue and approved correction.
Entered_By
Recommended
User/account ID
operator01
Use an approved staff identifier.
Entered_Date
Recommended
Date/time
2026-12-28
Use consistent timezone policy.
Reviewed_By
Conditional
User/account ID
reviewer01
Required for verified records.
Reviewed_Date
Conditional
Date/time
2026-12-29
Required for verified records.

2. Status values
Field
Allowed values
Meaning
Transcription_Status
Pending; In Progress; Digitized
Entry has not started; work underway; transcription entered.
Verification_Status
Not Reviewed; Under Review; Verified; Correction Required
Review workflow state.
Archive_Status
Not Scanned; Scanned; Quality Checked; Re-scan Required
State of the source image.

3. Data-entry rules
Store Urdu in Unicode-capable cells; use right-to-left display where supported.
Do not merge cells in the data table; one row represents one register entry.
Do not use colour as the only status indicator.
Do not invent missing values. Use an agreed value such as Unknown or Not Recorded and document it.
Preserve leading zeros and original numbering by storing identifiers as text.
Avoid duplicate records by checking register ID + page + entry number before creating a new row.
Keep dates in original and normalized fields separately; never guess calendar conversion.
4. Validation checks
Record_ID is unique and non-empty.
Register_ID and Archive_ID exist in their reference lists.
Page_Number and Entry_Number match the source page.
Verification_Status = Verified requires reviewer and review date.
Normalized date is valid and supported by the original date interpretation.
Required Urdu text fields are not replaced by transliteration.
