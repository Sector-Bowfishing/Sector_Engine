# Proposal: how Fish will use Vegetation's plant beds (2027-01-01)

**Status: PROPOSAL. Nothing here is built, approved or switched on.** Source: Sector_Ops #51, comments 8285530039 (ownership) and 8287516403 (this step). No fish facts are listed here: they stay in the
private research home. Vegetation's code and data were not opened for this. Its side is taken from Michael's words and from Fish's own input code.

## Who owns what
| Question | Owner |
|---|---|
| Where are the plants, how far do they reach, what type, when were they seen? | Vegetation |
| Which fish use plants like that, when, and for what? | Fish |
| Is the fish in this lake? | The source Fish already uses for presence |
| How warm is the water? | Water Temp |
| Is the fish legal to shoot here? | The policy layer, never this join |

## The join
For one lake, one bed, one fish and one night, Fish answers "do fish of this kind use beds like this at this time?"

1. **Is the bed known?** It needs a location, a type and a date seen, and the date must be recent enough. If not, the answer is UNKNOWN.
2. **Is the fish here?** If presence isn't established, there is no answer for that fish.
3. **Is there a matching claim?** A claim matches only if plant type, season, temperature range, time of day and activity all fit.
   - A claim silent on season, time of day or activity can still match, but the answer is marked "not specific" and its strength drops one level.
   - A spawning claim matches only inside that fish's spawning window. If the window can't be checked, the answer is UNKNOWN.
   - If the claim needs something we can't measure now, such as water temperature, the answer is UNKNOWN.
4. **What is the answer?** One of:

| Answer | When |
|---|---|
| USES | A checked claim fits, and no checked claim of equal or better strength disagrees |
| AVOIDS | A checked claim says fish stay out of beds like this, and no checked claim of equal or better strength disagrees |
| NO_LINK | A source tested for a link and found none. A source that just doesn't mention plants is UNKNOWN |
| MIXED | Checked claims of equal strength disagree. Both are shown. A weaker disagreeing claim is always listed beside the answer |
| UNKNOWN | Anything above is missing, or no source covers it |

5. **How strong?** The answer carries its weakest part: claim evidence, age of the bed sighting, or match quality. It never becomes a number until a test supports one.

## Rules that keep it honest
- **UNKNOWN is never turned into "no".** No bed seen from above doesn't mean no plants: Fish's input code already records that underwater plants can't be seen that way. A claim about underwater plants therefore
  stays UNKNOWN unless a survey reported that type.
- **Flooded land grass is its own type.** It isn't a water-plant bed. It depends on lake level, so a bed map alone can't answer it.
- **"Uses" doesn't mean "moves toward".** Movement needs tracking evidence and its own claim.
- **Place matters.** A claim from a northern river or harbor carries a "not tested in Southern reservoirs" mark.
- **Both inputs stay visible.** The answer names the bed's date and the claim's source, so a wrong answer can be traced.
- **No combined score and no recommendation** until the link passes a locked test (RS-29).

## What already exists in Fish
- `brains/fish/runtime/contracts_in.py` reads a plant class, density, source tier and date, and treats a sighting older than 45 days as not current.
- `brains/fish/runtime/vegetation_adapter.py` translates Vegetation's published state into that shape.
- `biological_rule.schema.json` has habitat rules with two plant classes: shallow plants and flooded plants.
- Today, "no plants seen" is read as "no flooded plants". This proposal would change that to UNKNOWN, which also needs Michael's yes.

## Gaps to close, in order
| Gap | Smallest change | Needs Michael's yes? |
|---|---|---|
| Rules can't tell underwater, floating and emergent plants apart | Optional plant-type field on a Fish habitat rule. Old rules keep working | Yes, before it's built (rule format) |
| Habitat rules can't say spawning or feeding. A separate spawn-timing rule exists, but it can't be tied to a plant type | Optional activity field | Yes, same change |
| The adapter drops underwater and flooded-land types | Map them once Vegetation publishes them | Yes. Contract between two Brains |
| No record of "no link found" | Add it beside favor and avoid | Yes, same change |
| One answer per lake, not per bed | Use Vegetation's bed location once it publishes one | Yes. Contract between two Brains |
| How old a sighting can be in winter | Already an open question for Michael | Yes |
| Claims aren't in approved Fish knowledge | A reviewed knowledge release | Yes. Release approval |

## What Fish would ask of Vegetation
Only what Michael listed: **location, extent, type, date seen**. Fish would also need "type not known" to be allowed as an answer. Ownership stays the
same, but the added fields and that value change a contract between two Brains, so they need Michael's yes.

## How we'd know it works
Before any use, a locked test on records with both a catch or tracked position and a plant type recorded at the time. The Upper Mississippi electrofishing and fyke-net catches are used up for this question.
The first version would run hidden, with no effect on any score.
