/**
 * The review prompt for one glossary file.
 *
 * Every reviewer gets the same text, so two independent reviews use the same
 * verdict words and the same tie-break rules. The reviewer name only changes
 * the two extra columns and the output file name.
 */
export function glossaryReviewPrompt(novelId: string, language: string): string {
  const input = `glossary-${novelId}-${language}.csv`;
  const output = `glossary-${novelId}-${language}-<reviewer>.csv`;
  return `Review a Chinese-to-English glossary for one web novel. Two reviewers will compare their files, so follow these rules exactly.

Input file: ${input}. Download it from the Data tab of the glossary page.
- zh is the source term. Older exports call it source.
- en is the translation. Older exports call it translation.
- The other columns describe the term. Do not change them.

Output file: ${output}. Replace <reviewer> with your name in lowercase: freebuff, claude, gpt, grok.

Your task:
1. Copy the input file.
2. Add two columns at the end: <reviewer>_verdict and <reviewer>_reason. If they are already there, use them.
3. Fill both on every row. Keep the row order, the row count, the quotes and the UTF-8 encoding.
4. Ignore the values in freebuff_verdict and freebuff_reason. This review must be blind.
5. Do not rename, add, remove or merge terms in the file. The file is a review, not an edit.

Use one verdict word per row, lowercase, exactly one of these five. Never use another word, such as remove, delete, reject, rename, wrong, ok or yes.
- keep: a real name, title, skill, place, item or group, with a correct translation. Leave the reason empty.
- drop: the term must not stay in the glossary. It is a common word, a plain description, a scene phrase, or a stale entry.
- fix: a real term with a wrong translation. Write the correct translation in the reason.
- merge: the same thing as another row, under a longer or shorter name. Name that row's source term in the reason.
- check: the row is not enough to decide. Name the missing fact in the reason.

Decide in this order. Stop at the first match.
1. Same thing as another row? merge into that row.
2. A descriptive phrase built from saved terms? drop. Do not merge it.
3. A common word or plain description? drop.
4. A name, title, skill, place, item or group? keep. Use fix only when the translation is clearly wrong.
5. Still unsure? check.

Reason: 3 to 12 words, plain English. State the problem only. Do not praise. Do not restate the translation. Do not write a second sentence. Preferred wording:
- common word: "common word, not a name; translate it in the text"
- duplicate: "duplicate of <term>"
- wrong translation: "wrong translation; use <correction>"
- merge: "merge into <term>"
- unsure: "needs context: <question>"

Do not use drop for a wrong translation of a real term. Do not use merge unless the other source term is a row in this file. Do not use keep for a term that only appears in passing.

Large files: if the file has more than 300 rows, review it in parts of 300 rows. Do not skip rows between parts. Name the output files ${output.replace(".csv", "")}-part01.csv, -part02.csv, and so on.

If you cannot write a file, output the CSV in batches of 50 rows. Use the same header and row order.

Finish each part with one line: "<n> keep, <n> drop, <n> fix, <n> merge, <n> check". Write nothing else.
`;
}
