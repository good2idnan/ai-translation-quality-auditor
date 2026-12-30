# Rules and interpretation

The screening score is a triage aid. A perfect score only means that the selected rules raised no flags. “No flags detected” can coexist with an unsupported addition. A disabled semantic pass is labeled “Not run”.

| Detector | What it flags | Main caveats |
| --- | --- | --- |
| Blank | Empty or whitespace-only candidate | Mandatory critical finding, always scores zero. |
| Quantities | Different multisets of decimal values, percentages, currencies, doses, durations, numeric dates and clock times | Conversions, idioms and contextual equivalence require review. Equal numbers attached to different subjects can escape detection. |
| Polarity | Unmatched negative cue, or different local polarity around pain | Clause boundaries and dialect variants can fool the cue list. A missing glossary concept can suppress a duplicate general cue warning. |
| Terminology | Arabic glossary concept without an English synonym | This is a possible omission. Implicit concepts, inflections and valid paraphrases can trigger it. Suggested terms are hints only. |
| Script | Arabic text remains in English | Names and quoted passages may be correct. |
| Repetition | An adjacent sequence of two to six words repeats | Intentional emphasis can match. |
| Length | Under 45% of source words for sources of seven or more words, or over 3.5 times the source with at least twelve output words | Lower priority only. Suppressed for repeated phrases and missing concepts. It cannot establish hallucination. |
| Reference | Case-insensitive multiset word-token F1 from 0 to 1 | Only runs for nonblank references when selected. A valid paraphrase may share no words at all. This measure contributes no score penalty. |

Digits from Western, Arabic-Indic and Eastern Arabic scripts are normalized on a separate copy. Grouping commas and Arabic thousands separators, decimal points, Arabic decimals and both percent signs are supported. Multiplicity matters. Units include mg, g, ml, kg, minutes, hours, days, SAR and USD with common Arabic alternatives. The parser distinguishes ٥ ملغ from 5 g. Numeric dates retain component order. A change from 03/04 to 04/03 within a full date is sent to review without assuming a locale. Clock times require minutes and accept AM, PM, ص and م. The small duration lexicon includes ساعتين, ساعة واحدة, يومين, دقيقتين and English equivalents. General number words, calendar conversion and medical dose equivalence remain unsupported.

The Healthcare pain rule uses a local cue window. Common cues include لا, لم, ليس, بدون, ما عندي, مو, no, not, never, without and contractions. Exceptions include لا بأس and not only. The editable Healthcare glossary lives in `backend/transaudit/glossary.json`. Each concept maps to an array of Arabic alternatives and an array of English alternatives. Use nonempty strings, put the suggested English term first and restart the service after editing. Review the effects on held-out text before release.

## Domain criteria

Each run uses exactly one glossary. The other built-in dictionaries and all judge instructions are in `backend/transaudit/domains.py`. Finance checks terms such as invoices and loans, Legal covers terms such as contracts and courts, and Hospitality covers stays and bookings. The optional judge receives the selected focus, such as preserving permission versus obligation in Legal. Judge suggestions have zero deduction. Custom terms participate in deterministic matching only and stay out of the judge instructions.

The terminology rule accepts literal alternatives, matches English without regard to case and allows common Arabic prefixes. It emits one major flag per missing concept, with the first English alternative as a suggestion. It does not test whether a term is used in the right sense. Regression comparisons require the same domain, glossary, checks and weights. The included examples exercise software behavior and do not establish domain accuracy.

## Counting

Each model receives the same source rows. For a completed run, the denominator is all input rows. For cancelled runs, check the processed count before comparing. Blank outputs count as failures. A candidate with multiple findings contributes once to flagged rows and at most once to critical rows. Category counts are per finding. The default score is max(0, 100 − 40 × critical − 15 × major − 5 × minor) after deduplication by code and evidence. Each finding records its nominal penalty. The mean includes zeros. Tied values stay tied.

Open flags count unreviewed rules and judge suggestions. Unsure is reported separately. Human-confirmed errors include confirmed findings and added missed errors. Confirmed rows count distinct candidates with any such error. A correction alone does not confirm a specific flag. Marking no error dismisses existing flags and conflicts with corrections or missed errors. Scores remain unchanged after review.

## Worked regression

For S001 the Arabic source says the wait was two hours, the doctor did not arrive and the nurse was helpful. Candidate A retains these points. Candidate B changes two hours to one and drops the doctor. At default weights the critical duration mismatch and major terminology finding reduce its score to 45. Candidate C adds an unsubstantiated statement about hospital cleanliness. The rules produce no flags for C. A reviewer should add an unsupported addition. The judge fixture is a validation test only. See [verification](verification.md) for the live model outcome.
