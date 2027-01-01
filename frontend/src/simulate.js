// Recovery simulator: spends each BDM's visit budget on at-risk outlets.
export const STRATEGIES = {
  best_return: "Best return per visit",
  biggest_first: "Biggest at-risk first",
  declining_first: "Declining outlets first",
};

export const DEFAULT_ASSUMPTIONS = {
  recovery: { Declining: 0.35, Quiet: 0.15 },
  visitsNeeded: { Declining: 2, Quiet: 3 },
  capacity: 10,
  weeks: 8,
  strategy: "best_return",
};

function expected(outlet, a) {
  return outlet.at_risk * (a.recovery[outlet.segment] || 0);
}

function need(outlet, a) {
  return Math.max(1, a.visitsNeeded[outlet.segment] || 1);
}

function score(outlet, a) {
  const perVisit = expected(outlet, a) / need(outlet, a);
  if (a.strategy === "biggest_first") {
    return outlet.at_risk;
  }
  if (a.strategy === "declining_first") {
    return (outlet.segment === "Declining" ? 1e12 : 0) + perVisit;
  }
  return perVisit;
}

export function simulate(outlets, a) {
  const groups = new Map();
  outlets.forEach((outlet) => {
    if (!groups.has(outlet.bdm_id)) {
      groups.set(outlet.bdm_id, {
        bdm_id: outlet.bdm_id,
        name: outlet.bdm_name,
        atRisk: 0,
        recovered: 0,
        visitsUsed: 0,
        budget: Math.max(0, Math.round(a.capacity * a.weeks)),
        covered: 0,
        total: 0,
        items: [],
      });
    }
    const group = groups.get(outlet.bdm_id);
    group.atRisk += outlet.at_risk;
    group.total += 1;
    group.items.push(outlet);
  });

  let visitsNeeded = 0;
  const perBdm = [];
  groups.forEach((group) => {
    let left = group.budget;
    const ranked = [...group.items].sort((x, y) => score(y, a) - score(x, a));
    ranked.forEach((outlet) => {
      visitsNeeded += need(outlet, a);
      const cost = need(outlet, a);
      if (cost <= left) {
        left -= cost;
        group.visitsUsed += cost;
        group.covered += 1;
        group.recovered += expected(outlet, a);
      }
    });
    delete group.items;
    perBdm.push(group);
  });
  perBdm.sort((x, y) => y.atRisk - x.atRisk);

  const sum = (key) => perBdm.reduce((total, g) => total + g[key], 0);
  const atRisk = sum("atRisk");
  const recovered = sum("recovered");
  return {
    perBdm,
    totals: {
      atRisk,
      recovered,
      remaining: atRisk - recovered,
      share: atRisk > 0 ? recovered / atRisk : 0,
      visitsUsed: sum("visitsUsed"),
      visitsNeeded,
      covered: sum("covered"),
      total: sum("total"),
    },
  };
}

export function sensitivity(outlets, a, caps) {
  return caps.map((capacity) => ({
    capacity,
    recovered: simulate(outlets, { ...a, capacity }).totals.recovered,
  }));
}
