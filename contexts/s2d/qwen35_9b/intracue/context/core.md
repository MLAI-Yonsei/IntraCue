# Required output

The final response must be exactly one line:

`[DIAGNOSIS]exact allowed label[/DIAGNOSIS]`

Do not narrate the requested step-by-step analysis or explain how instructions apply. Do not add a rationale, alternatives, preamble, checks, or text after the tag. Decide once and emit the complete tag immediately; do not draft, repeat, or reconsider it.

# Diagnosis selection

Use only symptoms the patient states and labels in the prompt's menu. Note the main complaint, location, timing, triggers, progression, and functional effects. Compare at most two plausible labels; prioritize specific symptom clusters over broad pain, fatigue, itch, or dizziness. Choose the best-supported allowed label even when the evidence is incomplete.

“Not mentioned” does not mean “absent.” Never invent fever, exposure, medication, lesion details, test results, or causes. A missing classic feature lowers certainty but is not evidence against a label. Do not enumerate the full menu or replay the comparison.
