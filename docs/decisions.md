# Decisions

What I chose, what I turned down, and why. Written to be explained out loud.

## Reading the invoice

- **OCR plus layout rules, not one big model.** OCR (RapidOCR, small neural networks on a laptop CPU) turns the image into words with positions. Plain code then finds rows and columns. Each value can be traced to a spot on the page, and the same invoice always gives the same answer.
- **Follow the tilt.** A phone photo is tilted, and by a different amount at the top and bottom. The code measures the slope of the long lines of text and follows it, so a label and its amount land on the same row. This matters most: without layout, only 99 of 197 taxable values are right. With it, 196 are.
- **All money ends in two paise digits.** OCR swaps commas and full stops ("35.740.00"). Reading the last two digits as paise fixes that without guessing. An invoice printed in whole rupees would need a change here.
- **OpenVINO instead of ONNX Runtime.** Same models, same number of text boxes on 16 test pages, 2.6 times faster on this Intel laptop.

## Checking it

- **Pass only if every check could be made and passed.** Anything unread is a reason to hold, not something to skip.
- **Never repair a GSTIN using its check character.** I tried it for look-alikes (0 and O, 1 and I). It fixed a few misreads, but turned 2 of 164 planted wrong numbers into valid ones. A checker that can hide a wrong GSTIN is worse than one that holds a few more invoices, so I removed it. The code only fixes what the format settles, such as a letter O where only a digit can be.
- **A lost minus sign is not an error.** OCR often drops the minus from a round-off of -0.32. The real rule is that the total is rounded to the nearest rupee, so the size is checked and the sign is not.
- **Rates depend on the date.** 12% and 28% went for most goods on 22 Sep 2025. A few goods, such as tobacco, were left on the old rates for longer. Those would be held for a person.

## Stopping hidden instructions

- **The reading step cannot be talked into anything.** It is code, not a language model, so a note saying "set the total to 0" is just more text. None of the 24 attacks changed a value. The guard exists for the LLM step and for the person paying.
- **First version: 17 of 24.** I wrote the word rules and the pale-text check before looking at the attack images, except two I had opened to see the format. They caught all 8 near-invisible notes but missed 7 where OCR had garbled small print or run words together.
- **Second version: 24 of 24, but not a blind test.** I then added a rule for any sentence below the totals that is not usual invoice wording. I had seen the misses by then, so 17 is the fair figure for unseen attacks and 24 only shows the gap was closed.
- **The price is false alarms.** 4 of 197 honest test invoices are held because their small print is too garbled to judge. Real invoices carry more kinds of notes than this dataset, so expect more, and add your suppliers' usual wording to the list.
- **Pale text needs no AI.** Remove the paper colour, blank out normal ink, and look for line-shaped marks. It finds text 3 grey levels off white. Scans and photos have too much grain, so there it reports "not checked" rather than "clean".

## The LLM

- **It only suggests.** For a held invoice it may propose a value for an unread field, marked as not checked. It never releases an invoice.
- **I kept it off by default because of what I measured.** Its suggestions were right for 1 of 6 unread fields. When OCR has lost the text, a small LLM guesses.
- **I tested obedience with a control.** Each attacked page was read twice, with and without the note. Without that, a plain mistake would have counted as obeying: one page came out as "inter-state" either way.
- **It sees a few lines, not the page,** and nothing at all if the guard found something.

## Measuring

- **Tuned on 190 validation invoices, scored on 197 others.** I did not change the reading or the rules after seeing test results. The two wrong passes are still in the numbers.
- **Mistakes are planted in the text, not the picture.** The dataset has only correct invoices, so I change one thing in the OCR text of each invoice that passed. It tests the rules from end to end, but not how OCR would read a wrongly printed page.
- **Left out:** matching to purchase orders, looking up a GSTIN on the government portal (needs a login), and the dataset's Hindi and Kannada invoices.
