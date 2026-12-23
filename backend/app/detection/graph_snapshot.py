"""Heavier whole-graph measures, refreshed weekly from past data only: communities and PageRank."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable

import networkx as nx

WINDOW = 45 * 86400.0


@dataclass
class GraphSnapshot:
    taken_at: float = 0.0
    pagerank: dict[str, float] = field(default_factory=dict)     # how central (x average node)
    fraud_rank: dict[str, float] = field(default_factory=dict)   # closeness to confirmed fraud (x average node)
    community: dict[str, int] = field(default_factory=dict)
    size: dict[int, int] = field(default_factory=dict)           # accounts per community
    flag_share: dict[int, float] = field(default_factory=dict)   # share of members that are confirmed fraud

    def community_stats(self, node: str) -> tuple[float, float]:
        cid = self.community.get(node)
        return (0.0, 0.0) if cid is None else (float(self.size[cid]), self.flag_share[cid])


def build_snapshot(transfers: Iterable[tuple[float, str, str, float]], last_use: dict[tuple[str, str], float],
                   flagged: dict[str, float], now: float) -> GraphSnapshot:
    weights: dict[tuple[str, str], float] = defaultdict(float)
    for ts, src, dst, _ in transfers:
        if ts >= now - WINDOW:
            weights[(src, dst) if src < dst else (dst, src)] += 1.0
    for (a, node), ts in last_use.items():
        if ts >= now - WINDOW:
            weights[(a, node)] += 3.0  # sharing a device or IP is a stronger tie than one payment
    if not weights:
        return GraphSnapshot(taken_at=now)
    g = nx.Graph()
    g.add_weighted_edges_from((u, v, w) for (u, v), w in weights.items())
    n = g.number_of_nodes()
    pagerank = {k: v * n for k, v in nx.pagerank(g, tol=1e-5).items()}
    seeds = {k: 1.0 for k in flagged if k in g}
    fraud_rank = {k: v * n for k, v in nx.pagerank(g, personalization=seeds, tol=1e-5).items()} if seeds else {}
    community, size, share = {}, {}, {}
    for cid, members in enumerate(nx.community.louvain_communities(g, seed=7, resolution=2.0, threshold=1e-4)):
        kinds = Counter(m.split(":", 1)[0] for m in members)
        size[cid] = kinds["account"]
        share[cid] = sum(m in flagged for m in members) / len(members)
        community.update(dict.fromkeys(members, cid))
    return GraphSnapshot(now, pagerank, fraud_rank, community, size, share)
