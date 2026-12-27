# Why a vote shows three different slots

A finalized vote on Solana Classic points at three slots. This is how `classic-check.py observe` would print them for the synthetic receipt in [examples/vote.json](examples/vote.json).

```text
root 1000 | voted 1032 | recorded 1034
```

They answer three questions about one validator.

- **Voted:** what is the newest block it has checked?
- **Recorded:** which block carried that vote into the ledger?
- **Root:** what is the newest block it can no longer give up?

## How this vote came about

| Slot | What happens |
| --- | --- |
| 1000 | The validator replays block 1000 and votes for it. |
| 1001 to 1009 | It votes for each block. Every new vote goes on top of the earlier ones. |
| 1010 | No vote for this slot. |
| 1011 to 1031 | It keeps voting. After 1031 it holds 31 votes, the most the Tower keeps. |
| 1032 | It replays block 1032 and votes for it. This 32nd vote pushes out the oldest one, and **1000 becomes the root**. |
| 1033 | The vote does not make it into this block. |
| 1034 | The leader includes the vote. **1034 is the recording slot.** |

## Recorded comes after voted

A validator votes for a block once it has finished replaying it, so the vote always travels in a later block. The vote program enforces this. It looks up the voted slot and its hash among the blocks before the one being built, and a block is never on its own list.

One slot is the smallest gap. A slow connection, a full block or a skipped slot makes it larger. Here it is two.

## Root trails behind voted

Each vote is a promise not to switch to a conflicting fork for a while. In the receipt, `confirmation_count` says how strong the promise is: a vote with count `n` holds for `2^n` slots. The newest vote starts at 1, and the count rises as votes pile up on top.

When a new vote no longer fits, the oldest one leaves the Tower. By then the validator treats it as permanent, so it becomes the root. With a full Tower, the root sits 31 votes behind the newest vote. That is 32 slots here, because slot 1010 has no vote.

Until the Tower is full, the root stays where it was when the validator started, so a new validator can show a root much further back.

## A vote that cannot be right

[examples/vote-ahead.json](examples/vote-ahead.json) is the same receipt with only the recording slot changed.

```text
root 1000 | voted 1032 | recorded 1031
```

It says block 1031 already contained a vote for block 1032, which did not exist yet. The checker stops with `Unexpected Tower history.` The result is the same if the recording slot is 1032. Suspect the source of the data first. This does not show that the validator broke a rule.

## What the three slots leave open

They show that one receipt is consistent with itself. They do not say why slot 1010 has no vote: it may have been skipped, or the validator may have missed it. They also cannot show who runs the validator or that it replayed the ledger on its own. To compare what two nodes report, [compare their block hashes](COMPARE.md).

The tests rebuild this receipt from its 32 votes and pass both files through the checker.

```sh
python3 -IBS -m unittest discover -s tests -p test_vote_example.py -v
```
