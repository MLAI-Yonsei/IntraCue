# Evaluation components

The native runner validates input hashes before it builds model requests. The medical adapter constructs the prompt from the question and retrieved context. It reads the answer and scoring bounds during evaluation. The bounded numeric parser handles expressions used by the supplied MedCalc-Bench-Verified scoring functions.

WorkspaceBench uses the selected readout, the matching item bank and the task-specific judge. The bundled WorkspaceBench components retain their [upstream license](../vendor/LICENSE). Their source revision is recorded in [jobs.json](../configs/jobs.json). The [runtime guide](../docs/EVALUATION.md) describes offline receipts and the optional external scoring step.
