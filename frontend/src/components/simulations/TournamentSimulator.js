import { createMemo, createSignal, For, Show } from "solid-js";

import PageTitle from "../ui/PageTitle";
import { nextRound, opponentStrength, rankTeams } from "./swiss.mjs";

// ============ UTILITY FUNCTIONS ============

function seededRandom(seed) {
  const x = Math.sin(seed * 9301 + 49297) * 49297;
  return x - Math.floor(x);
}

function generateScore(matchId) {
  const r1 = seededRandom(matchId * 7 + 3);
  const r2 = seededRandom(matchId * 13 + 7);
  const r3 = seededRandom(matchId * 17 + 11);
  const winner = 13 + Math.floor(r1 * 3); // 13-15
  const loser = 7 + Math.floor(r2 * 6); // 7-12
  return r3 > 0.5 ? [winner, loser] : [loser, winner];
}

function ordinalSuffix(num) {
  if (10 < num % 100 && num % 100 < 20) return "th";
  const lastDigit = num % 10;
  if (lastDigit === 1) return "st";
  if (lastDigit === 2) return "nd";
  if (lastDigit === 3) return "rd";
  return "th";
}

function distributeTeamsToPoolsSerpentine(numTeams, numPools) {
  const pools = Array.from({ length: numPools }, () => []);
  for (let seed = 1; seed <= numTeams; seed++) {
    const row = Math.floor((seed - 1) / numPools);
    const col = (seed - 1) % numPools;
    const poolIndex = row % 2 === 0 ? col : numPools - 1 - col;
    pools[poolIndex].push(seed);
  }
  return pools;
}

const POOL_NAMES = "ABCDEFGHIJKLMNOP";

const STAGE_COLORS = {
  pool: "blue",
  swiss: "teal",
  bracket: "purple",
  position_pool: "amber"
};

// ============ TOURNAMENT ALGORITHMS ============

function computePoolResults(matches, teamIds) {
  const results = {};
  teamIds.forEach((id, i) => {
    results[id] = {
      rank: i + 1,
      wins: 0,
      losses: 0,
      draws: 0,
      GF: 0,
      GA: 0
    };
  });

  for (const match of matches) {
    if (!match.team_1 || !match.team_2) continue;
    const t1 = match.team_1.id;
    const t2 = match.team_2.id;
    results[t1].GF += match.score_team_1;
    results[t1].GA += match.score_team_2;
    results[t2].GF += match.score_team_2;
    results[t2].GA += match.score_team_1;

    if (match.score_team_1 > match.score_team_2) {
      results[t1].wins++;
      results[t2].losses++;
    } else if (match.score_team_1 < match.score_team_2) {
      results[t2].wins++;
      results[t1].losses++;
    } else {
      results[t1].draws++;
      results[t2].draws++;
    }
  }

  // Rank by: wins desc, GD desc, GF desc
  const ranked = Object.entries(results).sort(([, a], [, b]) => {
    const wDiff = b.wins - a.wins;
    if (wDiff !== 0) return wDiff;
    const gdDiff = b.GF - b.GA - (a.GF - a.GA);
    if (gdDiff !== 0) return gdDiff;
    return b.GF - a.GF;
  });
  ranked.forEach(([, stats], i) => {
    stats.rank = i + 1;
  });

  return results;
}

function applyByeToResults(results, teamId) {
  results[teamId].draws += 1;
}

const pairKey = (a, b) => `${Math.min(a, b)}-${Math.max(a, b)}`;

function drawLots(teamIds, drawNumber) {
  const byLot = [...teamIds].sort(
    (a, b) =>
      seededRandom(drawNumber * 1000 + a) - seededRandom(drawNumber * 1000 + b)
  );
  return Object.fromEntries(byLot.map((id, i) => [id, i + 1]));
}

function drawOrder(teamIds, drawNumber) {
  return [...teamIds].sort(
    (a, b) =>
      seededRandom(drawNumber * 7919 + a) - seededRandom(drawNumber * 7919 + b)
  );
}

function swissStandings(matches, teamIds, teamsWithByes, lots) {
  const results = computePoolResults(matches, teamIds);
  for (const id of teamsWithByes) applyByeToResults(results, id);
  const games = matches.map(m => [
    m.team_1.id,
    m.team_2.id,
    m.score_team_1,
    m.score_team_2
  ]);
  const order = rankTeams(results, games, lots);
  const strength = opponentStrength(results, games);
  order.forEach((id, i) => {
    results[id].rank = i + 1;
    results[id].os = strength[id];
  });
  return { results, order };
}

function updateBracketSeeding(seeding, match) {
  if (!match.team_1 || !match.team_2) return { ...seeding };
  const newSeeding = { ...seeding };
  if (
    match.placeholder_seed_2 > match.placeholder_seed_1 &&
    match.score_team_2 > match.score_team_1
  ) {
    newSeeding[match.placeholder_seed_1] = match.team_2.id;
    newSeeding[match.placeholder_seed_2] = match.team_1.id;
  } else if (
    match.placeholder_seed_1 > match.placeholder_seed_2 &&
    match.score_team_1 > match.score_team_2
  ) {
    newSeeding[match.placeholder_seed_2] = match.team_1.id;
    newSeeding[match.placeholder_seed_1] = match.team_2.id;
  }
  return newSeeding;
}

function getBracketMatchName(start, end, seed1, seed2) {
  const bracketSize = end - start + 1;
  const seed = Math.min(seed1, seed2);

  if (bracketSize === 2) {
    if (seed === 1) return "Finals";
    return `${seed}${ordinalSuffix(seed)} Place`;
  }
  if (bracketSize === 4) {
    if (seed >= 1 && seed <= 4) return "Semi Finals";
    return `${start}-${end} Bracket`;
  }
  if (bracketSize === 8) {
    if (seed >= 1 && seed <= 8) return "Quarter Finals";
    return `${start}-${end} Bracket`;
  }
  return `${start}-${end} Bracket`;
}

function createBracketSequenceMatches(
  bracketRef,
  start,
  end,
  seqNum,
  matches,
  idCounter
) {
  for (let i = 0; i < Math.floor((end - start + 1) / 2); i++) {
    const seed1 = start + i;
    const seed2 = end - i;
    matches.push({
      id: idCounter.next++,
      name: getBracketMatchName(start, end, seed1, seed2),
      bracket: bracketRef,
      pool: null,
      swiss_round: null,
      position_pool: null,
      sequence_number: seqNum,
      placeholder_seed_1: seed1,
      placeholder_seed_2: seed2,
      team_1: null,
      team_2: null,
      score_team_1: 0,
      score_team_2: 0
    });
  }
  if (end - start > 1) {
    const mid = start + Math.floor((end - start + 1) / 2) - 1;
    createBracketSequenceMatches(
      bracketRef,
      start,
      mid,
      seqNum + 1,
      matches,
      idCounter
    );
    createBracketSequenceMatches(
      bracketRef,
      mid + 1,
      end,
      seqNum + 1,
      matches,
      idCounter
    );
  }
}

// ============ RECOMPUTATION ENGINE ============

function recomputeTournament(config, scoreOverrides) {
  const {
    numTeams,
    initialStage,
    numPools,
    swissRounds: numSwissRounds,
    numSwissGroups,
    teamNames,
    seeded,
    drawNumber
  } = config;

  // 1. Create teams
  const teams = Array.from({ length: numTeams }, (_, i) => ({
    id: i + 1,
    name: teamNames[i] || `Team ${i + 1}`
  }));
  const teamsById = {};
  teams.forEach(t => {
    teamsById[t.id] = t;
  });

  // 2. Initial seeding
  const initialSeeding = {};
  const startOrder = seeded
    ? teams.map(t => t.id)
    : drawOrder(
        teams.map(t => t.id),
        drawNumber
      );
  startOrder.forEach((id, i) => {
    initialSeeding[i + 1] = id;
  });
  let currentSeeding = { ...initialSeeding };

  const idCounter = { next: 1 };
  const stages = [];
  const allMatches = [];

  // 3. Create initial stage
  if (initialStage === "pools") {
    const poolDist = distributeTeamsToPoolsSerpentine(numTeams, numPools);

    poolDist.forEach((seedsInPool, poolIdx) => {
      const poolName = POOL_NAMES[poolIdx];
      const poolRef = { id: poolIdx + 1, name: poolName, type: "pool" };

      // Create round-robin matches
      const poolMatches = [];
      for (let i = 0; i < seedsInPool.length; i++) {
        for (let j = i + 1; j < seedsInPool.length; j++) {
          const matchId = idCounter.next++;
          const [s1, s2] = scoreOverrides[matchId] || generateScore(matchId);
          const m = {
            id: matchId,
            name: `${poolName}${i + 1} vs ${poolName}${j + 1}`,
            pool: poolRef,
            swiss_round: null,
            bracket: null,
            position_pool: null,
            sequence_number: 1,
            placeholder_seed_1: seeded ? seedsInPool[i] : null,
            placeholder_seed_2: seeded ? seedsInPool[j] : null,
            team_1: teamsById[initialSeeding[seedsInPool[i]]],
            team_2: teamsById[initialSeeding[seedsInPool[j]]],
            score_team_1: s1,
            score_team_2: s2
          };
          poolMatches.push(m);
          allMatches.push(m);
        }
      }

      // Compute results
      const teamIdsInPool = seedsInPool.map(s => initialSeeding[s]);
      const results = computePoolResults(poolMatches, teamIdsInPool);

      // Update current seeding from pool results
      const rankedTeams = Object.entries(results).sort(([, a], [, b]) => {
        const wDiff = b.wins - a.wins;
        if (wDiff !== 0) return wDiff;
        const gdDiff = b.GF - b.GA - (a.GF - a.GA);
        if (gdDiff !== 0) return gdDiff;
        return b.GF - a.GF;
      });
      const sortedSeeds = [...seedsInPool].sort((a, b) => a - b);
      rankedTeams.forEach(([teamId], idx) => {
        currentSeeding[sortedSeeds[idx]] = parseInt(teamId);
      });

      stages.push({
        type: "pool",
        name: `Pool ${poolName}`,
        matches: poolMatches,
        results,
        teamIds: teamIdsInPool,
        seeds: seedsInPool
      });
    });
  } else {
    // Swiss Groups
    const groupDist = distributeTeamsToPoolsSerpentine(
      numTeams,
      numSwissGroups
    );
    const multiGroup = numSwissGroups > 1;

    groupDist.forEach((seedsInGroup, groupIdx) => {
      const groupName = POOL_NAMES[groupIdx];
      const swissRef = {
        id: groupIdx + 1,
        name: groupName,
        type: "swiss"
      };
      const groupTeamIds = seedsInGroup.map(s => initialSeeding[s]);
      const lots = drawLots(groupTeamIds, drawNumber);
      const allSwissMatches = [];
      const playedPairs = new Set();
      const isOdd = groupTeamIds.length % 2 !== 0;
      const teamsWithByes = new Set();
      const sortedSeeds = [...seedsInGroup].sort((a, b) => a - b);

      let order = groupTeamIds;
      let swissResults = computePoolResults([], groupTeamIds);

      for (let round = 1; round <= numSwissRounds; round++) {
        let byeTeamId = null;
        let pairings;
        let labelOrder = order;
        if (round === 1) {
          if (isOdd) byeTeamId = order[order.length - 1];
          const active = order.filter(id => id !== byeTeamId);
          pairings = active
            .slice(0, active.length / 2)
            .map((id, i) => [id, active[active.length - 1 - i]]);
        } else {
          ({
            bye: byeTeamId,
            pairs: pairings,
            order: labelOrder
          } = nextRound(
            swissResults,
            allSwissMatches.map(m => [
              m.team_1.id,
              m.team_2.id,
              m.score_team_1,
              m.score_team_2
            ]),
            lots,
            teamsWithByes,
            playedPairs
          ));
        }
        if (byeTeamId !== null) teamsWithByes.add(byeTeamId);

        const roundMatches = [];
        const namePrefix = multiGroup ? `Swiss ${groupName} ` : "Swiss ";
        const label = id => {
          if (round > 1) return labelOrder.indexOf(id) + 1;
          return seeded ? groupTeamIds.indexOf(id) + 1 : null;
        };
        pairings.forEach(([t1Id, t2Id], matchIdx) => {
          const matchId = idCounter.next++;
          const [s1, s2] = scoreOverrides[matchId] || generateScore(matchId);
          const m = {
            id: matchId,
            name: `${namePrefix}R${round} M${matchIdx + 1}`,
            pool: null,
            swiss_round: swissRef,
            bracket: null,
            position_pool: null,
            sequence_number: round,
            placeholder_seed_1: label(t1Id),
            placeholder_seed_2: label(t2Id),
            team_1: teamsById[t1Id],
            team_2: teamsById[t2Id],
            score_team_1: s1,
            score_team_2: s2
          };
          roundMatches.push(m);
          allSwissMatches.push(m);
          allMatches.push(m);
          playedPairs.add(pairKey(t1Id, t2Id));
        });

        ({ results: swissResults, order } = swissStandings(
          allSwissMatches,
          groupTeamIds,
          teamsWithByes,
          lots
        ));

        // Update currentSeeding after each round: rank 1 → lowest seed, etc.
        order.forEach((teamId, idx) => {
          currentSeeding[sortedSeeds[idx]] = teamId;
        });
        const teamSeedMap = {};
        sortedSeeds.forEach(seed => {
          teamSeedMap[currentSeeding[seed]] = seed;
        });

        stages.push({
          type: "swiss",
          name: multiGroup
            ? `Swiss ${groupName} Round ${round}`
            : `Swiss Round ${round}`,
          matches: roundMatches,
          results: JSON.parse(JSON.stringify(swissResults)),
          round,
          totalRounds: numSwissRounds,
          byeTeamId,
          swissMatchesSoFar: [...allSwissMatches],
          teamSeedMap: seeded ? teamSeedMap : null
        });
      }
    });
  }

  // Snapshot seeding after pools/swiss, before brackets
  const postSeedingStageSeeding = { ...currentSeeding };

  // 4. Create brackets and position pools
  // Rules: first bracket is 1-8 (or 1-4 if <=4 teams), then remaining in 8s or 4s.
  // Odd leftover teams go into a position pool (round-robin).
  const bracketGroups = [];
  const positionPoolGroups = [];
  let cursor = 1;

  if (numTeams <= 4) {
    bracketGroups.push({ start: 1, end: numTeams });
    cursor = numTeams + 1;
  } else {
    // First bracket is 1-8 (or fewer if not enough teams)
    const firstEnd = Math.min(8, numTeams);
    bracketGroups.push({ start: 1, end: firstEnd });
    cursor = firstEnd + 1;
  }

  // Remaining teams: group into 8s, 4s, or 2s for brackets.
  // Odd leftover (3, 5) → position pool. 1 leftover → skip (last place bye).
  while (cursor <= numTeams) {
    const remaining = numTeams - cursor + 1;
    if (remaining >= 8) {
      bracketGroups.push({ start: cursor, end: cursor + 7 });
      cursor += 8;
    } else if (remaining >= 4 && remaining % 2 === 0) {
      // Even: 4, 6 → take 4 as bracket, continue
      bracketGroups.push({ start: cursor, end: cursor + 3 });
      cursor += 4;
    } else if (remaining === 2) {
      bracketGroups.push({ start: cursor, end: cursor + 1 });
      cursor += 2;
    } else if (remaining >= 3 && remaining % 2 === 1) {
      // Odd: 3, 5, 7 → position pool (round-robin)
      positionPoolGroups.push({ start: cursor, end: numTeams });
      cursor = numTeams + 1;
    } else {
      // Single team leftover — gets last place bye
      cursor = numTeams + 1;
    }
  }

  // Process brackets
  for (const group of bracketGroups) {
    const { start, end } = group;
    const bracketSize = end - start + 1;
    const bracketName = `${start}-${end}`;
    const bracketRef = {
      id: 100 + start,
      name: bracketName,
      type: "bracket"
    };

    const bracketMatches = [];
    if (bracketSize >= 2 && bracketSize % 2 === 0) {
      createBracketSequenceMatches(
        bracketRef,
        start,
        end,
        1,
        bracketMatches,
        idCounter
      );
    }

    // Populate teams into bracket from current seeding
    let bracketSeeding = {};
    for (let s = start; s <= end; s++) {
      bracketSeeding[s] = currentSeeding[s];
    }

    // Process bracket matches round by round
    const maxSeq = Math.max(...bracketMatches.map(m => m.sequence_number));
    for (let seq = 1; seq <= maxSeq; seq++) {
      const roundMatches = bracketMatches.filter(
        m => m.sequence_number === seq
      );
      for (const match of roundMatches) {
        match.team_1 = teamsById[bracketSeeding[match.placeholder_seed_1]];
        match.team_2 = teamsById[bracketSeeding[match.placeholder_seed_2]];

        const [s1, s2] = scoreOverrides[match.id] || generateScore(match.id);
        match.score_team_1 = s1;
        match.score_team_2 = s2;

        bracketSeeding = updateBracketSeeding(bracketSeeding, match);
        allMatches.push(match);
      }
    }

    // Write bracket results back to currentSeeding
    for (let s = start; s <= end; s++) {
      currentSeeding[s] = bracketSeeding[s];
    }

    const matchesByRound = {};
    for (const m of bracketMatches) {
      if (!matchesByRound[m.sequence_number]) {
        matchesByRound[m.sequence_number] = [];
      }
      matchesByRound[m.sequence_number].push(m);
    }

    stages.push({
      type: "bracket",
      name: `${bracketName} Bracket`,
      matches: bracketMatches,
      matchesByRound,
      seeding: bracketSeeding
    });
  }

  // Process position pools (odd leftover teams)
  for (const group of positionPoolGroups) {
    const { start, end } = group;
    const ppName = `${start}-${end}`;
    const ppRef = { id: 200 + start, name: ppName, type: "position_pool" };

    const seeds = [];
    for (let s = start; s <= end; s++) seeds.push(s);

    const ppMatches = [];
    for (let i = 0; i < seeds.length; i++) {
      for (let j = i + 1; j < seeds.length; j++) {
        const matchId = idCounter.next++;
        const t1 = teamsById[currentSeeding[seeds[i]]];
        const t2 = teamsById[currentSeeding[seeds[j]]];
        const [s1, s2] = scoreOverrides[matchId] || generateScore(matchId);
        const m = {
          id: matchId,
          name: `PP${i + 1} vs PP${j + 1}`,
          pool: null,
          swiss_round: null,
          bracket: null,
          position_pool: ppRef,
          sequence_number: 1,
          placeholder_seed_1: seeds[i],
          placeholder_seed_2: seeds[j],
          team_1: t1,
          team_2: t2,
          score_team_1: s1,
          score_team_2: s2
        };
        ppMatches.push(m);
        allMatches.push(m);
      }
    }

    const teamIdsInPP = seeds.map(s => currentSeeding[s]);
    const results = computePoolResults(ppMatches, teamIdsInPP);

    // Update currentSeeding from position pool results
    const rankedPP = Object.entries(results).sort(([, a], [, b]) => {
      const wDiff = b.wins - a.wins;
      if (wDiff !== 0) return wDiff;
      const gdDiff = b.GF - b.GA - (a.GF - a.GA);
      if (gdDiff !== 0) return gdDiff;
      return b.GF - a.GF;
    });
    rankedPP.forEach(([teamId], idx) => {
      currentSeeding[seeds[idx]] = parseInt(teamId);
    });

    stages.push({
      type: "position_pool",
      name: `${ppName} Position Pool`,
      matches: ppMatches,
      results,
      teamIds: teamIdsInPP,
      seeds
    });
  }

  return {
    teams,
    stages,
    allMatches,
    currentSeeding,
    postSeedingStageSeeding,
    teamsById,
    initialStage,
    seeded
  };
}

// ============ SUB-COMPONENTS ============

function StandingsTable(props) {
  const isSwiss = createMemo(() => !!props.swissMatches);

  const sortedResults = createMemo(() => {
    if (!props.results) return [];
    const swiss = isSwiss();
    return Object.entries(props.results)
      .map(([teamId, stats]) => ({
        ...stats,
        teamId: parseInt(teamId),
        teamName: props.teamsById[parseInt(teamId)]?.name || `Team ${teamId}`,
        points: swiss ? stats.wins * 2 + (stats.draws || 0) : null
      }))
      .sort((a, b) => a.rank - b.rank);
  });

  return (
    <div class="mt-3">
      <div class="overflow-x-auto rounded-lg shadow">
        <table class="w-full text-left text-sm text-gray-500 dark:text-gray-400">
          <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-400">
            <tr>
              <th class="px-4 py-2">#</th>
              <Show when={isSwiss() && props.teamSeedMap}>
                <th class="px-4 py-2" title="Tournament seed">
                  Seed
                </th>
              </Show>
              <th class="px-4 py-2">Team</th>
              <Show when={isSwiss()}>
                <th class="px-4 py-2" title="Points: Win=2, Draw=1, Loss=0">
                  Pts
                </th>
              </Show>
              <th class="px-4 py-2">W</th>
              <th class="px-4 py-2">L</th>
              <th class="px-4 py-2">D</th>
              <Show when={isSwiss()}>
                <th
                  class="px-4 py-2"
                  title="Opponent Strength: sum of opponents' points (higher = faced stronger opponents)"
                >
                  OS
                </th>
              </Show>
              <th class="px-4 py-2">GF</th>
              <th class="px-4 py-2">GA</th>
              <th class="px-4 py-2">GD</th>
            </tr>
          </thead>
          <tbody>
            <For each={sortedResults()}>
              {result => (
                <tr class="border-b bg-white dark:border-gray-700 dark:bg-gray-800">
                  <td class="px-4 py-2 font-medium">{result.rank}</td>
                  <Show when={isSwiss() && props.teamSeedMap}>
                    <td class="px-4 py-2 text-gray-400">
                      {props.teamSeedMap[result.teamId]}
                    </td>
                  </Show>
                  <td class="px-4 py-2 font-medium">{result.teamName}</td>
                  <Show when={result.points !== null}>
                    <td class="px-4 py-2 font-semibold">{result.points}</td>
                  </Show>
                  <td class="px-4 py-2">{result.wins}</td>
                  <td class="px-4 py-2">{result.losses}</td>
                  <td class="px-4 py-2">{result.draws}</td>
                  <Show when={isSwiss()}>
                    <td class="px-4 py-2">{result.os ?? 0}</td>
                  </Show>
                  <td class="px-4 py-2">{result.GF}</td>
                  <td class="px-4 py-2">{result.GA}</td>
                  <td class="px-4 py-2">{result.GF - result.GA}</td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <Show when={isSwiss()}>
        <p class="mt-1.5 text-xs text-gray-500 dark:text-gray-400">
          Pts: win 2, draw 1 (a bye counts as a 0–0 draw, 1 point). D: draws.
          OS: opponents' strength, the sum of your opponents' points. Teams
          level on points are ordered by head-to-head wins among them, then OS,
          then goal difference, then goals scored, then a lot drawn when the
          Swiss is set up. Whenever a step splits the tied teams, the order
          starts again among the teams still level.
        </p>
      </Show>
    </div>
  );
}

function MatchRow(props) {
  return (
    <div class="flex items-center gap-2 rounded border border-gray-200 bg-white px-3 py-2 dark:border-gray-700 dark:bg-gray-800">
      <span class="flex-1 text-right text-sm font-medium text-gray-900 dark:text-white">
        {props.match.team_1?.name || "TBD"}
      </span>
      <Show when={props.match.placeholder_seed_1 !== null}>
        <span class="text-xs text-gray-400">
          ({props.match.placeholder_seed_1})
        </span>
      </Show>
      <input
        type="number"
        class="w-12 rounded border border-gray-300 bg-gray-50 px-1 py-0.5 text-center text-sm font-bold text-gray-900 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
        value={props.match.score_team_1}
        min={0}
        onChange={e =>
          props.onScoreChange(props.match.id, [
            parseInt(e.target.value) || 0,
            props.match.score_team_2
          ])
        }
      />
      <span class="text-xs text-gray-400">-</span>
      <input
        type="number"
        class="w-12 rounded border border-gray-300 bg-gray-50 px-1 py-0.5 text-center text-sm font-bold text-gray-900 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
        value={props.match.score_team_2}
        min={0}
        onChange={e =>
          props.onScoreChange(props.match.id, [
            props.match.score_team_1,
            parseInt(e.target.value) || 0
          ])
        }
      />
      <Show when={props.match.placeholder_seed_2 !== null}>
        <span class="text-xs text-gray-400">
          ({props.match.placeholder_seed_2})
        </span>
      </Show>
      <span class="flex-1 text-sm font-medium text-gray-900 dark:text-white">
        {props.match.team_2?.name || "TBD"}
      </span>
    </div>
  );
}

function SeedingTable(props) {
  const entries = createMemo(() => {
    const rows = Object.entries(props.seeding || {});
    if (props.unseeded) {
      const teams = props.teamsById;
      return rows.sort(([, a], [, b]) =>
        (teams[a]?.name || "").localeCompare(teams[b]?.name || "", undefined, {
          numeric: true
        })
      );
    }
    return rows.sort(([a], [b]) => parseInt(a) - parseInt(b));
  });

  return (
    <div
      class={`mb-6 rounded-lg border border-${props.colorClass}-200 bg-${props.colorClass}-50 p-4 dark:border-${props.colorClass}-800 dark:bg-${props.colorClass}-900/30`}
    >
      <div class="mb-2 flex items-center justify-between gap-2">
        <h3
          class={`text-sm font-semibold text-${props.colorClass}-700 dark:text-${props.colorClass}-300`}
        >
          {props.title}
        </h3>
        {props.action}
      </div>
      <div class="overflow-x-auto rounded-lg shadow">
        <table class="w-full text-left text-sm text-gray-500 dark:text-gray-400">
          <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-400">
            <tr>
              <Show when={!props.unseeded}>
                <th class="px-4 py-2">Seed</th>
              </Show>
              <th class="px-4 py-2">Team</th>
            </tr>
          </thead>
          <tbody>
            <For each={entries()}>
              {([seed, teamId]) => (
                <tr class="border-b border-gray-200 dark:border-gray-700">
                  <Show when={!props.unseeded}>
                    <td class="px-4 py-2 font-medium">{seed}</td>
                  </Show>
                  <td class="px-4 py-2 font-medium">
                    {props.teamsById[teamId]?.name}
                  </td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
    </div>
  );
}

function StageSection(props) {
  const colorClass = () => STAGE_COLORS[props.stage.type] || "gray";

  return (
    <div class="mb-6 rounded-lg border border-gray-200 bg-white p-4 shadow dark:border-gray-700 dark:bg-gray-900">
      <h3
        class={`mb-3 text-lg font-bold text-${colorClass()}-600 dark:text-${colorClass()}-400`}
      >
        {props.stage.name}
        <Show when={props.stage.type === "swiss"}>
          <span class="ml-2 text-sm font-normal text-gray-500 dark:text-gray-400">
            (Round {props.stage.round}/{props.stage.totalRounds})
          </span>
        </Show>
      </h3>

      <div class="space-y-1.5">
        <Show when={props.stage.type === "bracket"}>
          <For
            each={Object.entries(props.stage.matchesByRound || {}).sort(
              ([a], [b]) => a - b
            )}
          >
            {([seqNum, matches]) => (
              <div class="mb-3">
                <h4 class="mb-1.5 text-xs font-semibold uppercase text-gray-500 dark:text-gray-400">
                  Round {seqNum}
                </h4>
                <div class="space-y-1.5">
                  <For each={matches}>
                    {match => (
                      <div class="flex items-center gap-2">
                        <span class="w-24 text-xs text-gray-400">
                          {match.name}
                        </span>
                        <div class="flex-1">
                          <MatchRow
                            match={match}
                            onScoreChange={props.onScoreChange}
                          />
                        </div>
                      </div>
                    )}
                  </For>
                </div>
              </div>
            )}
          </For>
        </Show>

        <Show when={props.stage.type !== "bracket"}>
          <For each={props.stage.matches}>
            {match => (
              <MatchRow match={match} onScoreChange={props.onScoreChange} />
            )}
          </For>
        </Show>
      </div>

      <Show when={props.stage.byeTeamId}>
        <div class="mt-2 rounded border border-teal-200 bg-teal-50 px-3 py-2 text-sm text-teal-700 dark:border-teal-800 dark:bg-teal-900/30 dark:text-teal-300">
          Bye: {props.teamsById[props.stage.byeTeamId]?.name} (0-0 draw, 1
          point)
        </div>
      </Show>

      <Show when={props.stage.results}>
        <StandingsTable
          results={props.stage.results}
          teamsById={props.teamsById}
          swissMatches={props.stage.swissMatchesSoFar}
          teamSeedMap={props.stage.teamSeedMap}
        />
      </Show>
    </div>
  );
}

// ============ MAIN COMPONENT ============

export default function TournamentSimulator() {
  const [numTeams, setNumTeams] = createSignal(8);
  const [initialStage, setInitialStage] = createSignal("pools");
  const [numPools, setNumPools] = createSignal(2);
  const [swissRounds, setSwissRounds] = createSignal(3);
  const [numSwissGroups, setNumSwissGroups] = createSignal(1);
  const [isGenerated, setIsGenerated] = createSignal(false);
  const [seeded, setSeeded] = createSignal(true);
  const [drawNumber, setDrawNumber] = createSignal(1);
  const [scoreOverrides, setScoreOverrides] = createSignal({});
  const [teamNames, setTeamNames] = createSignal(
    Array.from({ length: 24 }, (_, i) => `Team ${i + 1}`)
  );

  const suggestedPools = createMemo(() => {
    const n = numTeams();
    if (n <= 4) return 1;
    if (n <= 8) return 2;
    if (n <= 12) return 3;
    return 4;
  });

  const config = createMemo(() => ({
    numTeams: numTeams(),
    initialStage: initialStage(),
    numPools: numPools(),
    swissRounds: swissRounds(),
    numSwissGroups: numSwissGroups(),
    teamNames: teamNames(),
    seeded: seeded(),
    drawNumber: drawNumber()
  }));

  const computed = createMemo(() => {
    if (!isGenerated()) return null;
    return recomputeTournament(config(), scoreOverrides());
  });

  function handleScoreChange(matchId, scores) {
    setScoreOverrides(prev => ({ ...prev, [matchId]: scores }));
  }

  function handleGenerate() {
    setScoreOverrides({});
    setIsGenerated(true);
  }

  function handleRedraw() {
    setScoreOverrides({});
    setDrawNumber(n => n + 1);
  }

  function handleReset() {
    setIsGenerated(false);
    setScoreOverrides({});
  }

  function updateTeamName(index, name) {
    setTeamNames(prev => {
      const next = [...prev];
      next[index] = name;
      return next;
    });
  }

  const [showRules, setShowRules] = createSignal(false);

  return (
    <div class="mx-auto max-w-4xl">
      <PageTitle title="Tournament Simulator" center />

      {/* Collapsible Rules Section */}
      <div class="mb-6 rounded-lg border border-gray-200 bg-white dark:border-gray-700 dark:bg-gray-900">
        <button
          class="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-semibold text-gray-700 hover:bg-gray-50 dark:text-gray-300 dark:hover:bg-gray-800"
          onClick={() => setShowRules(!showRules())}
        >
          <span>Tournament Format & Rules</span>
          <span class="text-gray-400">{showRules() ? "−" : "+"}</span>
        </button>
        <Show when={showRules()}>
          <div class="border-t border-gray-200 px-4 py-3 text-sm text-gray-600 dark:border-gray-700 dark:text-gray-400">
            <div class="space-y-4">
              <div>
                <h4 class="font-semibold text-gray-800 dark:text-gray-200">
                  Tournament Stages
                </h4>
                <p class="mt-1">
                  A tournament has two phases: a{" "}
                  <span class="font-medium text-blue-600 dark:text-blue-400">
                    seeding stage
                  </span>{" "}
                  (Pools or Swiss) followed by a{" "}
                  <span class="font-medium text-purple-600 dark:text-purple-400">
                    bracket stage
                  </span>{" "}
                  for final placements.
                </p>
              </div>

              <div>
                <h4 class="font-semibold text-blue-700 dark:text-blue-400">
                  Pools
                </h4>
                <p class="mt-1">
                  Teams are divided into groups using serpentine seeding and
                  play a round-robin within each pool. Rankings are determined
                  by: wins, then head-to-head record, then goal difference, then
                  goals scored.
                </p>
              </div>

              <div>
                <h4 class="font-semibold text-teal-700 dark:text-teal-400">
                  Swiss Rounds
                </h4>
                <p class="mt-1">
                  Teams can be split into multiple Swiss groups (A, B, etc.)
                  using serpentine seeding — just like pools. Within each group,
                  teams play in each round, paired against opponents with
                  similar records. In round 1, seeds are paired top-vs-bottom (1
                  vs N, 2 vs N-1, etc.). In subsequent rounds, teams are paired
                  by current standings, avoiding rematches where possible. After
                  all rounds, each group's ranked teams are mapped back to their
                  original seed slots for bracket placement. In an unseeded
                  tournament the seeds are hidden: teams are drawn at random
                  into the starting order, and Redraw shuffles it again.
                </p>
              </div>

              <div>
                <h4 class="font-semibold text-teal-700 dark:text-teal-400">
                  Swiss — Odd Number of Teams
                </h4>
                <p class="mt-1">
                  When there is an odd number of teams, one team receives a{" "}
                  <span class="font-medium">bye</span> each round (a 0-0 draw
                  worth 1 point, with no goals scored or conceded). The bye is
                  given to the lowest-ranked team that hasn't already received a
                  bye. Each team can only receive one bye across all rounds.
                </p>
              </div>

              <div>
                <h4 class="font-semibold text-teal-700 dark:text-teal-400">
                  Swiss — Ranking & Tiebreakers
                </h4>
                <p class="mt-1">
                  Teams are ranked in this order. Each step only matters for
                  teams still level after the one before it:
                </p>
                <ol class="mt-1 list-inside list-decimal space-y-1 pl-2">
                  <li>
                    <span class="font-medium">Points</span> — win 2, draw 1, a
                    bye counts as a 0–0 draw (1 point)
                  </li>
                  <li>
                    <span class="font-medium">Head-to-head wins</span> among the
                    tied teams
                  </li>
                  <li>
                    <span class="font-medium">Opponent strength</span> — the sum
                    of the current points of every opponent played
                  </li>
                  <li>
                    <span class="font-medium">Goal difference</span>
                  </li>
                  <li>
                    <span class="font-medium">Goals scored</span>
                  </li>
                  <li>
                    <span class="font-medium">A random lot</span> drawn for each
                    team
                  </li>
                </ol>
                <p class="mt-1">
                  As soon as a step separates some teams, any teams still tied
                  start again from head-to-head. The original seed is never a
                  tie-breaker.
                </p>
              </div>

              <div>
                <h4 class="font-semibold text-purple-700 dark:text-purple-400">
                  Brackets
                </h4>
                <p class="mt-1">
                  After the seeding stage, teams are placed into elimination
                  brackets based on their final standings. The top 8 teams go
                  into the main bracket (or top 4 if 4 or fewer teams).
                  Remaining teams are grouped into brackets of 8, 4, or 2. If
                  there's an odd group left over, they play a position pool
                  (round-robin) instead.
                </p>
              </div>

              <div>
                <h4 class="font-semibold text-amber-700 dark:text-amber-400">
                  Position Pools
                </h4>
                <p class="mt-1">
                  When an odd number of remaining teams can't form an even
                  bracket, they play a round-robin position pool to determine
                  their final placement.
                </p>
              </div>
            </div>
          </div>
        </Show>
      </div>

      <Show
        when={isGenerated()}
        fallback={
          <div class="mx-auto max-w-xl space-y-6">
            {/* Team Count */}
            <div>
              <label class="mb-2 block text-sm font-medium text-gray-900 dark:text-white">
                Number of Teams
              </label>
              <input
                type="number"
                min={4}
                max={24}
                step={1}
                value={numTeams()}
                onInput={e => {
                  const val = parseInt(e.target.value) || 4;
                  const clamped = Math.max(4, Math.min(24, val));
                  setNumTeams(clamped);
                  setNumPools(
                    clamped <= 4 ? 1 : clamped <= 8 ? 2 : clamped <= 12 ? 3 : 4
                  );
                }}
                class="w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
              />
            </div>

            {/* Team Names */}
            <div>
              <label class="mb-2 block text-sm font-medium text-gray-900 dark:text-white">
                Team Names
              </label>
              <div class="grid grid-cols-2 gap-2">
                <For each={Array.from({ length: numTeams() }, (_, i) => i)}>
                  {i => (
                    <div class="flex items-center gap-2">
                      <Show when={seeded()}>
                        <span class="w-6 text-right text-xs text-gray-400">
                          {i + 1}.
                        </span>
                      </Show>
                      <input
                        type="text"
                        value={teamNames()[i]}
                        onInput={e => updateTeamName(i, e.target.value)}
                        class="flex-1 rounded border border-gray-300 bg-gray-50 px-2 py-1 text-sm text-gray-900 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
                      />
                    </div>
                  )}
                </For>
              </div>
            </div>

            {/* Seeding */}
            <div>
              <label class="mb-2 block text-sm font-medium text-gray-900 dark:text-white">
                Seeding
              </label>
              <div class="flex gap-3" role="group" aria-label="Seeding">
                <For
                  each={[
                    [true, "Seeded"],
                    [false, "Unseeded"]
                  ]}
                >
                  {([value, text]) => (
                    <button
                      class={`min-h-11 flex-1 rounded-lg border-2 px-4 py-3 text-sm font-medium transition-colors ${
                        seeded() === value
                          ? "border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400"
                          : "border-gray-300 text-gray-700 hover:border-gray-400 dark:border-gray-600 dark:text-gray-300"
                      }`}
                      aria-pressed={seeded() === value}
                      onClick={() => {
                        setScoreOverrides({});
                        setSeeded(value);
                      }}
                    >
                      {text}
                    </button>
                  )}
                </For>
              </div>
              <p class="mt-1 text-xs text-gray-500 dark:text-gray-400">
                <Show
                  when={seeded()}
                  fallback="Seeds are hidden. Teams start in a random order, and you can redraw it."
                >
                  Teams start in the order listed below, seed 1 first.
                </Show>
              </p>
            </div>

            {/* Initial Stage */}
            <div>
              <label class="mb-2 block text-sm font-medium text-gray-900 dark:text-white">
                Initial Stage
              </label>
              <div class="flex gap-3">
                <button
                  class={`flex-1 rounded-lg border-2 px-4 py-3 text-sm font-medium transition-colors ${
                    initialStage() === "pools"
                      ? "border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400"
                      : "border-gray-300 text-gray-700 hover:border-gray-400 dark:border-gray-600 dark:text-gray-300"
                  }`}
                  onClick={() => setInitialStage("pools")}
                >
                  Pools
                </button>
                <button
                  class={`flex-1 rounded-lg border-2 px-4 py-3 text-sm font-medium transition-colors ${
                    initialStage() === "swiss"
                      ? "border-teal-500 bg-teal-50 text-teal-700 dark:bg-teal-900/30 dark:text-teal-400"
                      : "border-gray-300 text-gray-700 hover:border-gray-400 dark:border-gray-600 dark:text-gray-300"
                  }`}
                  onClick={() => setInitialStage("swiss")}
                >
                  Swiss Round
                </button>
              </div>
            </div>

            {/* Stage-specific config */}
            <Show when={initialStage() === "pools"}>
              <div>
                <label class="mb-2 block text-sm font-medium text-gray-900 dark:text-white">
                  Number of Pools (suggested: {suggestedPools()})
                </label>
                <input
                  type="number"
                  min={1}
                  max={Math.floor(numTeams() / 2)}
                  value={numPools()}
                  onInput={e =>
                    setNumPools(
                      Math.max(
                        1,
                        Math.min(
                          Math.floor(numTeams() / 2),
                          parseInt(e.target.value) || 1
                        )
                      )
                    )
                  }
                  class="w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
                />
                <p class="mt-1 text-xs text-gray-500 dark:text-gray-400">
                  ~{Math.ceil(numTeams() / numPools())} teams per pool
                  <Show when={numTeams() % numPools() !== 0}>
                    {" "}
                    (uneven distribution)
                  </Show>
                </p>
              </div>
            </Show>

            <Show when={initialStage() === "swiss"}>
              <div>
                <label class="mb-2 block text-sm font-medium text-gray-900 dark:text-white">
                  Number of Swiss Groups
                </label>
                <input
                  type="number"
                  min={1}
                  max={Math.floor(numTeams() / 2)}
                  value={numSwissGroups()}
                  onInput={e =>
                    setNumSwissGroups(
                      Math.max(
                        1,
                        Math.min(
                          Math.floor(numTeams() / 2),
                          parseInt(e.target.value) || 1
                        )
                      )
                    )
                  }
                  class="w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
                />
                <p class="mt-1 text-xs text-gray-500 dark:text-gray-400">
                  ~{Math.ceil(numTeams() / numSwissGroups())} teams per group
                  (serpentine seeding)
                </p>
              </div>
              <div>
                <label class="mb-2 block text-sm font-medium text-gray-900 dark:text-white">
                  Number of Swiss Rounds
                </label>
                <input
                  type="number"
                  min={2}
                  max={numTeams() - 1}
                  value={swissRounds()}
                  onInput={e =>
                    setSwissRounds(
                      Math.max(
                        2,
                        Math.min(numTeams() - 1, parseInt(e.target.value) || 2)
                      )
                    )
                  }
                  class="w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
                />
              </div>
            </Show>

            {/* Bracket preview */}
            <div class="rounded-lg border border-gray-200 bg-gray-50 p-3 dark:border-gray-700 dark:bg-gray-800">
              <h4 class="mb-1 text-sm font-medium text-gray-700 dark:text-gray-300">
                Bracket Stage (auto-configured)
              </h4>
              <p class="text-xs text-gray-500 dark:text-gray-400">
                <Show when={numTeams() <= 4}>1-{numTeams()} Bracket</Show>
                <Show when={numTeams() > 4 && numTeams() <= 8}>
                  1-{numTeams()} Bracket
                </Show>
                <Show when={numTeams() > 8}>
                  1-8 Bracket
                  {(() => {
                    const parts = [];
                    let c = 9;
                    while (c <= numTeams()) {
                      const r = numTeams() - c + 1;
                      if (r >= 8) {
                        parts.push(`${c}-${c + 7} Bracket`);
                        c += 8;
                      } else if (r >= 4 && r % 2 === 0) {
                        parts.push(`${c}-${c + 3} Bracket`);
                        c += 4;
                      } else if (r === 2) {
                        parts.push(`${c}-${c + 1} Bracket`);
                        c += 2;
                      } else if (r >= 3 && r % 2 === 1) {
                        parts.push(`${c}-${numTeams()} Position Pool`);
                        c = numTeams() + 1;
                      } else {
                        c = numTeams() + 1;
                      }
                    }
                    return parts.length ? " + " + parts.join(" + ") : "";
                  })()}
                </Show>
              </p>
            </div>

            {/* Generate Button */}
            <button
              class="w-full rounded-lg bg-blue-600 px-5 py-3 text-center text-sm font-medium text-white hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-field-indigo-500 focus:ring-offset-2 dark:bg-blue-500 dark:hover:bg-blue-600"
              onClick={handleGenerate}
            >
              Generate Tournament
            </button>
          </div>
        }
      >
        {/* Simulation Display */}
        <div>
          <div class="mb-4 flex items-center justify-between">
            <button
              class="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 dark:border-gray-600 dark:text-gray-300 dark:hover:bg-gray-800"
              onClick={handleReset}
            >
              New Simulation
            </button>
            <button
              class="rounded-lg border border-orange-300 px-4 py-2 text-sm font-medium text-orange-700 hover:bg-orange-50 dark:border-orange-600 dark:text-orange-300 dark:hover:bg-orange-900/30"
              onClick={() => setScoreOverrides({})}
            >
              Reset All Scores
            </button>
          </div>

          {/* Initial Tournament Standings */}
          <SeedingTable
            title={seeded() ? "Initial Tournament Seedings" : "Teams"}
            unseeded={!seeded()}
            action={
              <Show when={!seeded()}>
                <button
                  class="min-h-11 rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 dark:border-gray-600 dark:text-gray-300 dark:hover:bg-gray-800"
                  onClick={handleRedraw}
                >
                  Redraw
                </button>
              </Show>
            }
            seeding={
              computed()?.teams?.reduce((acc, t, i) => {
                acc[i + 1] = t.id;
                return acc;
              }, {}) || {}
            }
            teamsById={computed()?.teamsById || {}}
            colorClass="gray"
          />

          {/* Seeding Stages (Pools / Swiss) */}
          <For
            each={(computed()?.stages || []).filter(
              s => s.type === "pool" || s.type === "swiss"
            )}
          >
            {stage => (
              <StageSection
                stage={stage}
                teamsById={computed()?.teamsById || {}}
                onScoreChange={handleScoreChange}
              />
            )}
          </For>

          {/* Tournament Standings after Seeding Stage */}
          <Show when={computed()?.postSeedingStageSeeding}>
            <SeedingTable
              title={`Tournament Seedings after ${
                computed().initialStage === "swiss" ? "Swiss" : "Pools"
              }`}
              seeding={computed().postSeedingStageSeeding}
              teamsById={computed()?.teamsById || {}}
              colorClass="teal"
            />
          </Show>

          {/* Bracket & Position Pool Stages */}
          <For
            each={(computed()?.stages || []).filter(
              s => s.type !== "pool" && s.type !== "swiss"
            )}
          >
            {stage => (
              <StageSection
                stage={stage}
                teamsById={computed()?.teamsById || {}}
                onScoreChange={handleScoreChange}
              />
            )}
          </For>

          {/* Final Seeding */}
          <Show when={computed()}>
            <SeedingTable
              title="Final Tournament Standings"
              seeding={computed().currentSeeding}
              teamsById={computed()?.teamsById || {}}
              colorClass="green"
            />
          </Show>
        </div>
      </Show>
    </div>
  );
}
