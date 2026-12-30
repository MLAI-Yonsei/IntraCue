# General calculation rules

- Identify the requested quantity, named method/version, units, and encounter/time anchor. Use the first untreated values for the encounter being assessed; do not switch to a separate earlier or later encounter just because it appears in the history. If the question explicitly asks for a pre-treatment state and the note contrasts pretreatment values with later treated values, use the pretreatment values. If the timeline is genuinely ambiguous, do not force a choice from an unrelated historical result.
- Extract only inputs relevant to the method. Silence is not positive evidence; do not infer a finding from an unrelated diagnosis or symptom. If a required input is genuinely missing, do not invent or borrow it.
- Apply the stated formula, units, and exact thresholds once. Keep full precision through intermediate steps; round only at the end or as requested. For scores, assess each criterion once using mutually exclusive ranges, then sum once.
- For calendar calculations, use date arithmetic including leap years; do not count the start date as an extra day. Preserve the sign of ratios and gaps.
- After one calculation and a brief check, stop. Return only a concise result, ending with a standalone `Answer: <value>` line. Do not repeat the calculation or continue reconsidering a settled result.
- Format dates as `MM/DD/YYYY` and date ranges as `MM/DD/YYYY to MM/DD/YYYY`.
