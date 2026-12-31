import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { TowerVote } from './src/TowerVote'

const card = (voted: number, slot = 432) =>
  renderToStaticMarkup(
    createElement(TowerVote, {
      slot,
      instructions: [
        {
          programId: 'Vote111111111111111111111111111111111111111',
          parsed: {
            info: {
              towerSync: {
                root: 400,
                lockouts: [
                  { slot: 430, confirmation_count: 2 },
                  { slot: voted, confirmation_count: 1 },
                ],
              },
            },
          },
        },
      ],
    }),
  )

test('shows a vote for an earlier slot', () => {
  assert.match(card(431), /recorded this vote one slot later/)
  assert.match(card(431, 434), /recorded this vote 3 slots later/)
})

test('hides a vote for the recording slot or a later one', () => {
  assert.equal(card(432), '')
  assert.equal(card(433), '')
})
