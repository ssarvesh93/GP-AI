# Checkpoints

Work is saved to GitHub in small, tested steps. Each checkpoint has its own branch, so any session can stop and the next one can carry on from the last line marked done.

| Branch | What it contains | State |
| --- | --- | --- |
| `checkpoint/1-backend` | Backend for milestones 1 to 6 with its tests | Done |
| `checkpoint/2-frontend` | Doctor interface, milestone 7 | Next |
| `checkpoint/3-release` | Browser walkthrough and run guide, milestone 8 | Not started |

To return to a checkpoint: `git checkout checkpoint/1-backend`. To come back: `git checkout main`.

## Picking up the work later

1. Read the open issues in the lowest open milestone.
2. Run the tests: `cd backend`, then `python -m pytest`.
3. Finish one issue, run the tests again, commit with `Closes #<issue>`, and push.
