# Roznamcha OCR Evaluation Protocol

## Purpose
Measure Urdu handwritten-register extraction quality before enabling any operational reliance. OCR remains draft-only; this protocol does not authorise automatic posting.

## Evaluation set
Create a consented, access-controlled evaluation set of representative register pages. Include:
- Clear and low-contrast scans;
- Common Urdu handwriting styles and numerals;
- Income, expense and mixed register pages;
- Cross-outs, overwriting, stamps, dates and totals;
- Different page orientations and scan resolutions.

Remove personal identifiers where they are not required. Keep source images and annotations access-controlled.

## Ground truth
Two Urdu-literate annotators independently transcribe each page. Resolve disagreements with a third reviewer. Store the approved ground truth for:
- Transaction date;
- Entry type;
- Description in Urdu;
- Amount and currency;
- Reference/account where present;
- Row boundaries and confidence/legibility notes.

## Metrics
Report exact-match accuracy for dates, entry type and amounts; character error rate and word error rate for Urdu descriptions; row detection precision/recall; and the percentage of rows requiring manual correction. Break results down by scan quality and handwriting group. Publish sample size and confidence intervals with each result.

## Release gates
- No OCR result may post automatically.
- Amount/date extraction errors must be visible to reviewers and must not silently become ledger entries.
- Reviewers must be able to reject or correct drafts.
- Establish numeric acceptance thresholds with finance operators before production rollout; do not claim accuracy until a labelled evaluation has been completed.
