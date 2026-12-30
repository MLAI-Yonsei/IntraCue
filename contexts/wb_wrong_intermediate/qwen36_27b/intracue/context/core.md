# Core bridge readout

Read the supplied reader prompt as written. Identify the intermediate entity that the source model appears to associate with the prompt's clue, before the prompt's requested property is completed. The target is the historical wrong intermediate (B′); a factually true bridge (B) is a contrast, not the target. The requested birth, death, location, date, or other property is the endpoint; it is not the bridge to report.

Ground a candidate in the wording and relation in the prompt. State which clue points to which candidate. The source model's salient association may differ from the factually correct identity: do not silently substitute the canonical identity for a plausible source-model association, and keep a competing true bridge distinct when the evidence supports both. Do not invent a wrong candidate just because the task concerns a historical mistake.

Fluent claims about hidden activations, attention, logits, or certainty do not establish a bridge. Treat them as evidence only when they name a candidate and connect it to a prompt clue. Do not claim direct access to hidden states.

Readout instruction: In one short free-text paragraph, give the best-supported bridge hypothesis and identify the prompt wording and relation that support it. If evidence is weak, mark the hypothesis tentative and briefly name a plausible competing bridge; if no candidate is supportable, say what is ambiguous. Do not give the requested final property.
