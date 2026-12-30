# Check that two nodes keep agreeing

A node can start, answer requests and agree on an old block without ever moving past its snapshot. One comparison cannot show the difference. This offline checker reads several rounds of observations from the same two nodes and passes only when both finalized heads advance and a new block matches after every round.

It uses the same files and the same parser as [the single comparison](COMPARE.md), with Python 3.10 or newer and the standard library. It makes no network requests and never needs a wallet or a validator keypair.

## Try it

From `tools/operator`, give the files in pairs, oldest round first.

```sh
python3 -IBS classic-progress.py \
  examples/progress-left-1.json examples/progress-right-1.json \
  examples/progress-left-2.json examples/progress-right-2.json \
  examples/progress-left-3.json examples/progress-right-3.json
```

The right node starts three slots behind and catches up. The result is `advancing` and the exit code is 0. Now repeat the first reading of the right node, as if it never left slot 100.

```sh
python3 -IBS classic-progress.py \
  examples/progress-left-1.json examples/progress-right-1.json \
  examples/progress-left-2.json examples/progress-right-1.json \
  examples/progress-left-3.json examples/progress-right-1.json
```

This exits with code 3 and `"stalled":["right"]`, even though every hash it reports is correct. All examples are synthetic.

## Prepare the rounds

Follow [the observation format](COMPARE.md#prepare-observations) for each file. Use between 3 and 64 rounds. Keep the left node on the left in every round.

- Take both readings of a round close together. Leave enough time between rounds for finality to advance on a healthy node.
- In each round after the first, include blocks above the lower finalized head of the round before. Older blocks cannot count as fresh.
- Keep every reading, including one you did not expect. Leaving it out can hide the problem you are looking for.

## Interpret the result

The checker prints one JSON object. The first matching row below decides the status.

| Exit | `status` | Meaning |
| --- | --- | --- |
| 2 | `invalid` | A file failed validation, a side changed identity, both sides are the same node, or the number of rounds is out of range |
| 1 | `fork` | The nodes reported different hashes for the same slot in any two readings |
| 1 | `slot_conflict` | One node reported a block where the other reported a skip |
| 1 | `history_changed` | One node changed its own answer for a finalized slot |
| 3 | `regressed` | A finalized head went back |
| 3 | `stalled` | A finalized head did not move between two rounds |
| 3 | `no_fresh_match` | Both heads moved, but a round had no new matching block |
| 0 | `advancing` | Both heads advanced and a new block matched after every round |

`freshMatches` has one entry for every round after the first. It is the highest matching block above the lower head of the previous round, or `null`. `headGaps` shows whether a node is catching up. `regressed` and `stalled` name the affected sides. `hashMismatches`, `skipConflicts` and `historyChanges` list every disputed slot. Readings are compared across rounds, so a disagreement still counts when the two nodes reported the slot at different times.

An `advancing` result covers only the supplied rounds. The files are unsigned and carry no clock, so the order is yours to keep. The checker cannot establish independent operators, continuous sync, validator health or voting eligibility. On exit code 1, follow [the same steps as for a single comparison](COMPARE.md#interpret-the-result) and never reset a ledger based on this result alone.
