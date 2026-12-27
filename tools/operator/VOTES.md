# Read a vote receipt

A vote receipt contains three slot numbers that are easy to confuse. In a healthy receipt they are all different, and always in this order.

```text
root 108  <  latest vote 140  <  recorded 142
```

| Number | Field | Meaning |
| --- | --- | --- |
| Recorded | `slot` | The block that contains the vote transaction |
| Voted | the last `tower.lockouts` entry | The newest block the validator is voting for |
| Root | `tower.root` | The newest block the validator has permanently committed to |

## A valid receipt

All slots here are synthetic. The example shows only the fields that carry slots. A real receipt also has a signature, payer, status and program list, which the checker validates too.

```json
{
  "slot": 142,
  "tower": {
    "root": 108,
    "lockouts": [
      {"slot": 109, "confirmation_count": 31}, {"slot": 110, "confirmation_count": 30},
      {"slot": 111, "confirmation_count": 29}, {"slot": 112, "confirmation_count": 28},
      {"slot": 113, "confirmation_count": 27}, {"slot": 114, "confirmation_count": 26},
      {"slot": 115, "confirmation_count": 25}, {"slot": 116, "confirmation_count": 24},
      {"slot": 117, "confirmation_count": 23}, {"slot": 118, "confirmation_count": 22},
      {"slot": 119, "confirmation_count": 21}, {"slot": 120, "confirmation_count": 20},
      {"slot": 121, "confirmation_count": 19}, {"slot": 122, "confirmation_count": 18},
      {"slot": 123, "confirmation_count": 17}, {"slot": 124, "confirmation_count": 16},
      {"slot": 126, "confirmation_count": 15}, {"slot": 127, "confirmation_count": 14},
      {"slot": 128, "confirmation_count": 13}, {"slot": 129, "confirmation_count": 12},
      {"slot": 130, "confirmation_count": 11}, {"slot": 131, "confirmation_count": 10},
      {"slot": 132, "confirmation_count": 9}, {"slot": 133, "confirmation_count": 8},
      {"slot": 134, "confirmation_count": 7}, {"slot": 135, "confirmation_count": 6},
      {"slot": 136, "confirmation_count": 5}, {"slot": 137, "confirmation_count": 4},
      {"slot": 138, "confirmation_count": 3}, {"slot": 139, "confirmation_count": 2},
      {"slot": 140, "confirmation_count": 1}
    ]
  }
}
```

### Why the recording slot is later than the vote

A validator votes for a block after it has received and replayed it. The vote is itself a transaction, so it has to travel to a leader and fit into a later block. Block 140 cannot contain a vote for block 140.

The smallest possible gap is one slot. Here it is two, because the vote for 140 landed in 142. Network delay, a busy leader or a skipped slot can all widen the gap. One wide gap does not show that a validator is unhealthy.

### Why the root is much older than the vote

The validator keeps its recent votes in a stack called the Tower. `confirmation_count` starts at 1 for the newest vote and grows as more votes are stacked on top. A vote with count `n` locks the validator out of conflicting forks for `2^n` slots, so older votes are harder to abandon.

The stack holds at most 31 votes. When one more is added to a full stack, the oldest vote leaves it and becomes the root. The validator will not roll back past that point. In this example, the vote for 140 pushed out 108.

The distance is counted in votes, not slots. The root is 32 slots behind the latest vote here, although the stack holds 31 votes, because there is no vote for slot 125. That slot may have been skipped, or the validator may not have voted on it. The receipt alone cannot tell you which.

## An invalid receipt

This receipt claims that block 139 recorded a vote for block 140. The recording block would have to contain a vote for a block that did not exist yet.

```json
{
  "slot": 139,
  "tower": {
    "root": 108,
    "lockouts": [
      {"slot": 138, "confirmation_count": 2}, {"slot": 140, "confirmation_count": 1}
    ]
  }
}
```

`classic-check.py observe` stops with `Unexpected Tower history.` A receipt that records a vote in the same slot it votes for is rejected for the same reason. Treat this as bad or inconsistent data from the source. It does not show how the validator actually voted.

## What a receipt cannot show

A consistent receipt shows that the reported slots make sense together. It does not prove that the validator replayed the chain independently, stayed online or is run by a separate operator. To check blocks between two nodes, [compare their finalized hashes](COMPARE.md).

The offline tests read both JSON examples from this page and run them through the checker.

```sh
python3 -IBS -m unittest discover -s tests -p test_votes.py -v
```
