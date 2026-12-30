# Opioid morphine milligram equivalents (MME)

Triggers: MME, morphine milligram equivalents, daily morphine equivalent, CDC opioid conversion, tramadol, hydromorphone, methadone, fentanyl.

- Calculate each medication's total daily dose first (`dose per administration × administrations per day`), convert to the units required by its route-specific factor, multiply by that factor, then sum the daily MME.
- Conversion factors used for these CDC 2022 tasks: hydromorphone = 5 MME per mg; tramadol = 0.2 MME per mg; methadone = 4.7 MME per mg. Do not use older hydromorphone/tramadol factors or an 8-fold methadone multiplier.
- Fentanyl factors depend on route and dose units. The transdermal factor is 2.4 when the dose is in mcg/hour; do not apply it to a buccal/transmucosal dose in mcg. For buccal/transmucosal fentanyl, use the route-specific factor of 0.13 MME per mcg when that formulation is supplied.
- Keep full precision through the sum. Return the requested daily MME as a number, with no opioid dose units mixed into the MME value.
