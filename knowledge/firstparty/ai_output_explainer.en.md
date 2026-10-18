<!-- first-party: project-authored (MIT) -->
# What the AI screening output means

This page explains the screening-support output shown for a lung tissue slide:
the model-predicted subtype, the model confidence number, and the heatmap
overlay. It is project-authored explanatory text, not clinical evidence, and it
is never cited as medical guidance.

## What the model-predicted subtype means

The model compares the slide against patterns it learned from labeled
training slides and reports which subtype the slide was most similar to: lung
adenocarcinoma (LUAD) or lung squamous cell carcinoma (LUSC). This is a
similarity statement about image patterns, not a diagnosis. Only a qualified
pathologist, reviewing the slide together with the full clinical context, can
diagnose lung cancer and its subtype.

## What model confidence means

Next to the subtype you will see a model confidence number between 0 and 1.
This number says how strongly the slide matched the reported subtype inside
the model. Remember that model confidence, not severity, is what this number
expresses: a high value does not mean advanced disease, and a low value does
not mean mild disease. Confidence says nothing about stage, prognosis, or how
urgent the case is.

## What the heatmap shows

The heatmap colours the regions of the slide that most influenced the model.
Bright regions contributed more to the reported subtype than dim regions. Read
the heatmap as association, not localisation: bright areas are associated with
the prediction, but they do not outline a tumour, mark its borders, or locate
cancer cells. The overlay is an explanation aid for reviewers, not a map for
procedures or treatment planning.

## Not a diagnosis

This output is screening support for education and decision support only. Do
not start, stop, or change any treatment based on it. The typical next steps
are confirmation by an experienced lung pathologist, staging work-up, and
discussion with the care team, including biomarker testing where appropriate.
If urgent symptoms are present, such as coughing up blood or severe difficulty
breathing, seek emergency care promptly rather than waiting for any AI result.
