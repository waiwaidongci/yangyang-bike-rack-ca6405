"""Blind-test selection of the approved correspondence map (对应图).

The package implements the street blind-test protocol from the task brief:

1. Two *approved* CA maps each seal a per-site rack recommendation derived from
   the new points' bike-size shares (commitment before the reveal).
2. The ground-truth "most parked rack" is revealed per site; equal site weight;
   a pick matching any rack tied for first scores one vote.
3. Late alias records can prove that a map was trained on a canonical site
   (under an alias): that map's vote at the site becomes ``unknown`` while the
   opponent's valid vote is untouched.
4. The winning map may open trial classes only while it still leads on the
   full roster under the most adverse (conservative) tally.
5. Alias confirmations and class openings are serialized through one
   append-only ledger in posting order; openings are admitted or blocked at
   the point-in-time score; admitted classes are handed over bound to the map
   that won at that moment; scores at any ledger sequence are readable back.

The CA math and the placement planner are the repository's own production
modules (``src.domain.algorithm`` / ``src.domain.handoff``); this package only
adds the blind-test orchestration around them.
"""

__version__ = "1.0.0"
