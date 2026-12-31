export type Instruction = {
  programId?: string
  parsed?: {
    type?: string
    info?: { towerSync?: { root?: number; lockouts?: { slot: number; confirmation_count: number }[] } }
  }
}

export function TowerVote({ instructions, slot }: { instructions: Instruction[]; slot: number }) {
  const tower = instructions.find(
    (ix) => ix.programId === 'Vote111111111111111111111111111111111111111' && ix.parsed?.info?.towerSync,
  )?.parsed?.info?.towerSync
  const votes = tower?.lockouts
  const latest = votes?.at(-1)?.slot
  if (!votes?.length || typeof latest !== 'number' || !Number.isSafeInteger(latest) || latest >= slot)
    return null
  const gap = slot - latest
  return (
    <section className="tower" aria-label="Tower vote">
      <h3>Validator vote</h3>
      <div className="tower-numbers">
        <span>
          Latest slot voted on<b>{latest.toLocaleString('en-US')}</b>
        </span>
        <span>
          Vote recorded in<b>{slot.toLocaleString('en-US')}</b>
        </span>
        {tower?.root != null && (
          <span>
            Root slot<b>{tower.root.toLocaleString('en-US')}</b>
          </span>
        )}
      </div>
      <p>
        The ledger recorded this vote{' '}
        {gap === 1 ? 'one slot later' : gap.toLocaleString('en-US') + ' slots later'}
        . The root marks the history the validator has committed to.
      </p>
      <details>
        <summary>Voting history in this receipt ({votes.length} slots)</summary>
        <p>Slots are listed from the oldest vote to the newest.</p>
        <ol>
          {votes.map((v) => (
            <li key={v.slot}>{v.slot.toLocaleString('en-US')}</li>
          ))}
        </ol>
      </details>
    </section>
  )
}
