# Milwaukee Cream City Chronicles

An offline terminal RPG about surviving a Milwaukee social work caseload. Travel across 23 neighborhoods, help clients through absurd crises, turn billable hours into rent money, and try to keep your sourdough from becoming a problem for the entire city.

## Play

You need Python 3.10 or newer and a terminal that displays UTF-8. There are no runtime dependencies or online accounts.

From a checkout, run `python caseworker.py`. To install the game in your Python environment, run `python -m pip install .`, then `cream-city`. If you have a release wheel, install it with `python -m pip install milwaukee_cream_city_chronicles-1.0.0-py3-none-any.whl`. An installed copy can also be launched with `python -m milwaukee_cream_city_chronicles`.

Use `--fast` to skip animation delays and screen clearing, or `--version` to check the installed version.

## Your first shift

1. Start a new game. You're downtown with $60. Use `5` in the game to see who's on your caseload and where they live.
2. Use `2` to travel, `3` for landmarks and food, and `4` to visit a client. Pick an affordable ride: travel can build stress, and food or a quiet visit can help.
3. Use `Q` to take a side quest, or help a client in crisis to earn hours. Travel to **The Center** and use `7` to submit your timesheet and get paid.
4. Use `9` to save. Use `0` to return to the title menu, with an option to save before leaving.

This is a sandbox, with no required ending. At zero HP or full stress your run can end; you can start over or load a previous save. The game contains strong language, drinking, drug references, and dark workplace humor. Milwaukee locations inspire the satire; the game isn't a current restaurant guide.

## Saves and trophies

Save slots and the local trophy collection are JSON files in `~/.cream_city_chronicles/` (under your home directory on Windows, too). Back up that folder to keep your progress. The game reads the previous `save_<slot>.json` format; older files that never recorded companion progress can't recover it. The game saves only when you choose to save.

Trophies are game collectibles, not blockchain assets. Their hashes let you check whether the stored trophy data matches its ID; they are not proof of ownership or authenticity.

## Development

- Tests: `python -m unittest discover -s tests -v`
- Correctness lint: `ruff check .`
- Release artifacts: install `build` and `twine`, then run `python -m build` and `python -m twine check --strict dist/*`.

See [CHANGELOG.md](CHANGELOG.md) for release notes and [LICENSE](LICENSE) for license terms.
