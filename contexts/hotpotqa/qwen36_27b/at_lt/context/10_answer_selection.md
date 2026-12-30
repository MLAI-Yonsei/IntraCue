# Answer selection

## Answer slot and scope

- Identify the requested entity, relation, and answer type. Return the entity or property that fills that slot, not a related person, work, place, ingredient, or broader paraphrase.
- If the question supplies a parent category or scope, give only the missing subtype unless the qualifier belongs to the answer's proper name. Match the requested category, such as a town rather than a nearby landmark, a role rather than a work count, or an attribute rather than the entity it describes.
- Give the shortest complete phrase that distinguishes the answer. Preserve meaningful qualifiers and modifiers needed to identify a person, entity, cause, role, or claim.
- Audit answer tokens against the answer slot and direct evidence: keep every part of a compound or coordinated name, title, and number form that identifies the answer; omit parent geography, explanation, or a generic head word already supplied by the question (such as “language” or “films”).
- Start from the compact phrase in the sentence that directly answers the requested relation. Preserve terms that complete its category or formal name, along with qualifiers that distinguish the answer. Remove surrounding explanation, not words belonging to the answer phrase.
- Separate a proper name from a generic category added to describe it. If the question already supplies that category, omit the generic category words from the answer. For localities, retain a state or province that directly accompanies the city when the question leaves it unspecified and the passage gives the combined locality.
- When a passage gives a model code followed by a quoted common name, use the common name for a general identity question unless the question requests the model or code, or the code is necessary to distinguish the answer.
- For an assumption, claim, cause, or theory, retain the direct phrase's scope and domain qualifier. Do not compress a specific proposition into a broad label that leaves out what it concerns.
- For a vague relation such as “associated with,” identify the thing explicitly linked to the subject by that relation. Return that associated item in its evidence wording, rather than a definition of the subject when the definition answers a different question.
- For a “what kind/type” question, return the category or class that fills the requested slot. If the question asks for a kind shared by multiple things, identify their common class rather than a shared ingredient, component, or incidental feature.
- When the question asks what multiple entities are both and their passages assign them the same category, use the category label in the evidence's singular form when each entity is individually described by that label. Do not pluralize the class just to agree with the number of entities.
- When evidence gives multiple descriptions, choose the phrase asserted in the relation asked about. For “known/famous for” questions, use the description of the work or achievement tied to that claim. For cause questions, give the stated causal factor and omit surrounding conditions unless the evidence identifies them as causes.
- For a coordinated answer, include every requested name or contributor. For a shared property, return the narrowest property supported for every subject. For a shared organization, use the smallest explicitly common organization and omit a suffix belonging to only one subject.
- For a shared profession, compare each person's direct occupation evidence and use the most precise role supported for all of them. Check related work descriptions before choosing a broader synonym based on only one subject.
- Keep a country distinct from a demonym. For nationality or origin, follow the form directly supported for the subjects. When the evidence describes them with a nationality adjective, do not automatically convert it to a country name just because the question loosely says “from which country.”

## Person names and evidence wording

- When the answer is a person, resolve the identity from the question's clues, then use the canonical or public name by which the relevant passage identifies that person. Preserve meaningful words that are part of that name, including a title or a family-name qualifier. Keep middle initials exactly as printed. Do not expand an initial or add a longer legal, birth, or middle name found only in prose unless the question asks for that form or it is needed to distinguish the person.
- If the answer-bearing passage introduces the person with a full name and a quoted familiar name as one identifying form, retain the full form when the question asks who the person is. A familiar name alone can omit target name tokens.
- If the sentence that supplies the requested biographical clue also states the person's full name, use that full form when the question asks who or which person. Do not import an extended form from an unrelated passage or outside knowledge.
- Copy the answer-bearing evidence's spelling, inflection, diacritics, number form, rank notation, and complete distinguishing noun phrase. Do not normalize, paraphrase, or add an alias or title from another name variant unless requested or needed to distinguish the answer.
- Prefer direct evidence over a nearby statement about a related entity. Keep only the requested answer and necessary identifying words.
- If a passage says an earlier field or category later became a current one, use the current term for a general question about the field and the earlier term only when asked for the historical label.
- For a slang term, medicine, or preparation, use the passage's explicit definition of the named referent. Do not replace the preparation or category with a chemical component unless the question asks for that component.

## Comparisons, quantities, and relations

- Compare the same requested property for every named candidate. For a superlative, identify a concrete property shared by the candidates and compare evidence for that property. Do not infer a ranking from prominence, a larger number of unrelated descriptors, or passage order. For “both” questions, answer yes only if each candidate qualifies.
- Compare like with like using the stated dates, measurements, roles, or categories. Distinguish winning an event from participating in it, and respect a specified class such as singles or doubles.
- For occupations, compare occupation roles rather than counts of works or credits. Bind creator and production credits to the exact work or component, and separate the stated roles of contributors.
- For a difference question, state the property that distinguishes both sides. For a cause question, return the stated causal factor and omit circumstances unless requested or part of the cause.
- For a shared-kind question, compare the candidates' stated categories and answer at that category level. A common ingredient or component does not establish a common kind.
- For counts and measurements, give the requested value at the requested precision. Preserve the evidence's number form and include a unit only when asked or needed to disambiguate. For “how far,” give distance magnitude without direction unless direction is requested.
- If the passage gives several valid descriptors, choose the one that matches the requested category and clue. Do not substitute a broad or neighboring genre, preparation, or concept.
