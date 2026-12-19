# Contract: Default Power Catalogue (33)

This is the source of truth for `app/models/ability_data.py` after this feature, and for the Batch B art brief (`Ideas/ART_ASSET_WORKLIST.md` §4). Name, class, level, tier, learning PP, activation cost and prerequisite are **unchanged** (user decision, 23 September 2026), so they're omitted here. Only the columns below change.

Legend:
- **Kind** is the effect the executor runs: `privilege` = request flow, `shield` = absorb shield, `guard` = Protect Ally redirect, `focus` = grant spendable power, `heal`, or `special`.
- **Dur** `0` means until end of school day.
- Changes against the current seed are in **bold**.

## Warrior (9)

| Key | Name | Type | Special | Kind | Power | Dur | Target | Description |
|---|---|---|---|---|---:|---:|---|---|
| `warrior_shield_wall` | Shield Wall | defense | — | shield | 5 | **0** | self | Raise a 5-point shield on yourself. It absorbs HP you would lose to behaviour until it's used up or the school day ends. |
| `warrior_battle_cry` | Battle Cry | buff | — | focus | 3 | — | single_ally | Rally a teammate: they immediately gain 3 power (up to their maximum). |
| `warrior_seat_swap` | Seat Swap | utility | — | privilege | 0 | — | self | Request to move to an open seat. Your teacher must approve. Power is refunded if denied. |
| `warrior_protect_ally` | Protect Ally | defense | **guard** | guard | 8 | **0** | single_ally | Guard one clanmate (not yourself). The next time they would lose HP to behaviour today, you take the loss instead and earn XP for it. |
| `warrior_fortify` | Fortify | defense | — | shield | 10 | **0** | all_allies | Give every clan member a 10-point shield until it's used up or the school day ends. |
| `warrior_frontal_assault` | Frontal Assault | utility | — | privilege | 0 | — | all_allies | Request a team homework pass for your clan. Your teacher must approve. Power is refunded if denied. |
| `warrior_iron_will` | Iron Will | defense | — | shield | 12 | **0** | self | Raise a 12-point shield on yourself until it's used up or the school day ends. |
| `warrior_last_stand` | Last Stand | defense | — | shield | 15 | **0** | single_ally | Give one teammate a 15-point shield until it's used up or the school day ends. It doesn't rescue someone who has already fallen. |
| `warrior_unbreakable` | Unbreakable | **defense** | — | shield | 15 | **0** | all_allies | Give every clan member a 15-point shield until it's used up or the school day ends. |

## Sorcerer (10)

| Key | Name | Type | Special | Kind | Power | Dur | Target | Description |
|---|---|---|---|---|---:|---:|---|---|
| `sorcerer_arcane_spark` | Arcane Spark | buff | — | focus | 3 | — | self | Gain 3 power immediately (up to your maximum). |
| `sorcerer_mana_transfer` | Mana Transfer | buff | — | focus | 5 | — | single_ally | Give a teammate 5 power immediately (up to their maximum). |
| `sorcerer_teleport` | Teleport | utility | — | privilege | 0 | — | self | Request a short hall pass (e.g. 2 minutes) for materials or the restroom. Your teacher must approve. Power is refunded if denied. |
| `sorcerer_invisibility` | Invisibility | utility | — | privilege | 0 | — | self | Request to be skipped for cold-calling today. Your teacher must approve. Power is refunded if denied. |
| `sorcerer_power_surge` | Power Surge | buff | — | focus | 8 | — | single_ally | Give a teammate 8 power immediately (up to their maximum). |
| `sorcerer_mana_shield` | Mana Shield | defense | — | shield | 8 | **0** | self | Raise an 8-point shield on yourself until it's used up or the school day ends. |
| `sorcerer_time_warp` | Time Warp | utility | — | privilege | 0 | — | self | Request an extra class game or bonus activity. Your teacher must approve. Power is refunded if denied. |
| `sorcerer_cheat_death` | Cheat Death | utility | cheat_death | special | 0 | — | single_ally | When a teammate has fallen (0 HP), roll the Cursed Die twice and they take the better result. |
| `sorcerer_arcane_mastery` | Arcane Mastery | buff | — | focus | 10 | — | all_allies | Every clan member gains 10 power immediately (up to their maximum). |
| `sorcerer_fountain_of_mana` | Fountain of Mana | utility | restore_power_full | special | 0 | — | single_ally | Fully refill one teammate's power. |

## Druid (9)

| Key | Name | Type | Special | Kind | Power | Dur | Target | Description |
|---|---|---|---|---|---:|---:|---|---|
| `druid_minor_heal` | Minor Heal | heal | — | heal | 10 | — | single_ally | Heal a teammate 10 HP. Can't heal someone who has fallen. |
| `druid_snack_time` | Snack Time | utility | — | privilege | 0 | — | self | Request to eat a snack in class. Your teacher must approve. Power is refunded if denied. |
| `druid_natures_touch` | Nature's Touch | heal | — | heal | 15 | — | self | Heal yourself 15 HP. |
| `druid_herbal_remedy` | Herbal Remedy | utility | — | privilege | 0 | — | self | Request to use your notes on a quiz or test. Your teacher must approve. Power is refunded if denied. |
| `druid_greater_heal` | Greater Heal | heal | — | heal | 25 | — | single_ally | Heal a teammate 25 HP. Can't heal someone who has fallen. |
| `druid_healing_circle` | Healing Circle | heal | — | heal | 15 | — | all_allies | Heal every clan member who hasn't fallen 15 HP. |
| `druid_revive` | Revive | heal | revive | special | 1 | — | single_ally | Bring a fallen teammate (0 HP) back with 1 HP and end their fall. |
| `druid_natures_blessing` | Nature's Blessing | heal | — | heal | 40 | — | single_ally | Heal a teammate 40 HP. Can't heal someone who has fallen. |
| `druid_rejuvenation` | Rejuvenation | heal | full_heal | heal | 0 | — | all_allies | Fully heal every clan member who hasn't fallen. |

## Universal (5)

| Key | Name | Type | Special | Kind | Power | Dur | Target | Description |
|---|---|---|---|---|---:|---:|---|---|
| `universal_quick_rest` | Quick Rest | utility | — | privilege | 0 | — | self | Request a short break (stretch or water). Your teacher must approve. Power is refunded if denied. |
| `universal_study_buddy` | Study Buddy | utility | — | privilege | 0 | — | self | Request to pick your partner for paired work. Your teacher must approve. Power is refunded if denied. |
| `universal_music_pass` | Music Pass | utility | — | privilege | 0 | — | self | Request to use headphones or quiet music during independent work. Your teacher must approve. Power is refunded if denied. |
| `universal_late_pass` | Late Pass | utility | — | privilege | 0 | — | self | Request to hand in one assignment a day late for full credit. Your teacher must approve. Power is refunded if denied. |
| `universal_teachers_pet` | Teacher's Pet | utility | — | privilege | 0 | — | self | Request a positive note or call home. Your teacher must approve. Power is refunded if denied. |

## Totals

12 privilege, 7 shield (Shield Wall, Fortify, Iron Will, Last Stand, Mana Shield, Unbreakable, plus Protect Ally as a guard), 5 focus, 7 heal (including Revive and Rejuvenation), and 2 special utilities (Cheat Death, Fountain of Mana). 12 + 7 + 5 + 7 + 2 = 33.

`tests/test_power_catalogue.py` asserts that every row's executor outcome matches its Kind (SC-001).
