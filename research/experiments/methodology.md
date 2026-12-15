# Independent Spanish support cases

Use the English seed in prompts/instruction.txt and the union of train and dev IDs as a shared distractor index during the pilot. For each later gate use only the document IDs listed for its split in datasets/corpora.json. Load Plata documents from research/retrieval/plata.json and Nu documents from datasets/nu.json. The split manifests share neither document IDs nor source URLs. The Nu corpus includes two additional documents to distinguish related topics.

- Train on 12 new Plata cases about applications, transfers, business accounts and credit features.
- Select candidates on six separate app and security cases.
- Freeze first. Evaluate on six ATM and Apple payment cases, then six cases for Nu México. Never use either gate for tuning.

These are hand-authored development fixtures. The previous retrieval smoke suite already covered every Plata document. New wording and distinct prompts do not guarantee semantic novelty or unseen products across the project's history. The family split applies within this suite. Keep gate texts out of optimizer inputs.

Check citations against the relevant IDs. Apply each required regular expression to Spanish answer text with case-insensitive search. Reject any forbidden match. The tests exercise source wording, missing evidence and contradiction controls. Lexical matches can miss valid paraphrases and cannot prove factual correctness. Review errors independently before drawing conclusions.

The Nu snapshot paraphrases Nu México's public articles on Cajitas (questions 8, 10, 12 and 13), app settings (automatic payment and virtual cards) and Ayuda Nu (damage, loss and suspicious sites). URLs and retrieval date are in each record. Recheck for policy changes before reuse. No customer data or acceptance benchmark material is included.
