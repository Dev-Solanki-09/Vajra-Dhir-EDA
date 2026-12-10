//! Pure-Rust Sugiyama Hierarchical Layered Schematic & Architecture Layout Engine.
//! Replaces `elkjs` with deterministic, offline, zero-EPL-dependency orthogonal layout.

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SugiyamaTier {
    PowerUp,
    Signal,
    GroundDown,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SugiyamaNode {
    pub id: String,
    pub width: i64,
    pub height: i64,
    pub tier: SugiyamaTier,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SugiyamaEdge {
    pub id: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SugiyamaGraph {
    pub nodes: Vec<SugiyamaNode>,
    pub edges: Vec<SugiyamaEdge>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LaidOutNode {
    pub id: String,
    pub x: i64,
    pub y: i64,
    pub width: i64,
    pub height: i64,
    pub layer: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LaidOutEdge {
    pub id: String,
    pub points: Vec<[i64; 2]>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LaidOutGraph {
    pub width: i64,
    pub height: i64,
    pub nodes: Vec<LaidOutNode>,
    pub edges: Vec<LaidOutEdge>,
    pub algorithm: String,
}

/// Deterministic Sugiyama layered layout:
/// 1. Longest-path rank assignment (breaking cycles greedily)
/// 2. Barycenter crossing minimization (4 sweeps)
/// 3. Tier-aware vertical coordinate assignment & orthogonal edge routing
pub fn layout_sugiyama(graph: &SugiyamaGraph) -> LaidOutGraph {
    if graph.nodes.is_empty() {
        return LaidOutGraph {
            width: 640,
            height: 340,
            nodes: Vec::new(),
            edges: Vec::new(),
            algorithm: "vd-rust-sugiyama-v1".into(),
        };
    }

    let node_idx: HashMap<&str, usize> = graph
        .nodes
        .iter()
        .enumerate()
        .map(|(i, n)| (n.id.as_str(), i))
        .collect();
    let n = graph.nodes.len();
    let mut adj: Vec<Vec<usize>> = vec![Vec::new(); n];
    let mut rev_adj: Vec<Vec<usize>> = vec![Vec::new(); n];
    let mut in_deg = vec![0usize; n];

    for e in &graph.edges {
        if let (Some(&u), Some(&v)) = (node_idx.get(e.source.as_str()), node_idx.get(e.target.as_str()))
        {
            if u != v {
                adj[u].push(v);
                rev_adj[v].push(u);
                in_deg[v] += 1;
            }
        }
    }

    // Kahn topological layering with deterministic cycle fallback
    let mut rank = vec![0usize; n];
    let mut rem_in = in_deg.clone();
    let mut visited = vec![false; n];
    let mut queue: Vec<usize> = (0..n).filter(|&i| rem_in[i] == 0).collect();
    let mut processed = 0usize;
    let mut cursor = 0usize;

    while processed < n {
        if cursor >= queue.len() {
            if let Some(next_u) = (0..n).find(|&i| !visited[i]) {
                queue.push(next_u);
            } else {
                break;
            }
        }
        let u = queue[cursor];
        cursor += 1;
        if visited[u] {
            continue;
        }
        visited[u] = true;
        processed += 1;
        for &v in &adj[u] {
            if !visited[v] {
                rank[v] = rank[v].max(rank[u] + 1);
                rem_in[v] = rem_in[v].saturating_sub(1);
                if rem_in[v] == 0 {
                    queue.push(v);
                }
            }
        }
    }

    let mut layers: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
    for (i, &r) in rank.iter().enumerate() {
        layers.entry(r).or_default().push(i);
    }

    // 4-sweep barycenter crossing minimization
    let max_r = layers.keys().copied().max().unwrap_or(0);
    for _ in 0..4 {
        for r in 1..=max_r {
            let prev_pos: HashMap<usize, usize> = layers
                .get(&(r - 1))
                .map(|v| v.iter().enumerate().map(|(pos, &id)| (id, pos)).collect())
                .unwrap_or_default();
            if let Some(cur) = layers.get_mut(&r) {
                cur.sort_by(|&a, &b| {
                    let ba = barycenter(&rev_adj[a], &prev_pos);
                    let bb = barycenter(&rev_adj[b], &prev_pos);
                    ba.partial_cmp(&bb)
                        .unwrap_or(std::cmp::Ordering::Equal)
                        .then_with(|| a.cmp(&b))
                });
            }
        }
    }

    let col_spacing = 80i64;
    let row_spacing = 48i64;
    let mut laid_nodes = vec![
        LaidOutNode {
            id: String::new(),
            x: 0,
            y: 0,
            width: 0,
            height: 0,
            layer: 0,
        };
        n
    ];

    let mut cur_x = 32i64;
    let mut max_h = 340i64;
    for (&r, order) in &layers {
        let mut max_w_in_layer = 120i64;
        let mut cur_y = 32i64;
        // Partition within layer by tier (PowerUp -> Signal -> GroundDown)
        let mut sorted = order.clone();
        sorted.sort_by_key(|&idx| match graph.nodes[idx].tier {
            SugiyamaTier::PowerUp => 0u8,
            SugiyamaTier::Signal => 1u8,
            SugiyamaTier::GroundDown => 2u8,
        });
        for idx in sorted {
            let gn = &graph.nodes[idx];
            max_w_in_layer = max_w_in_layer.max(gn.width);
            laid_nodes[idx] = LaidOutNode {
                id: gn.id.clone(),
                x: cur_x,
                y: cur_y,
                width: gn.width,
                height: gn.height,
                layer: r,
            };
            cur_y += gn.height + row_spacing;
        }
        max_h = max_h.max(cur_y + 32);
        cur_x += max_w_in_layer + col_spacing;
    }

    let total_w = cur_x.max(640);
    let mut laid_edges = Vec::with_capacity(graph.edges.len());
    let seen_ch: HashSet<(usize, usize)> = HashSet::new();
    let _ = seen_ch;
    for (ei, e) in graph.edges.iter().enumerate() {
        if let (Some(&u), Some(&v)) = (node_idx.get(e.source.as_str()), node_idx.get(e.target.as_str()))
        {
            let nu = &laid_nodes[u];
            let nv = &laid_nodes[v];
            let sx = nu.x + nu.width;
            let sy = nu.y + nu.height / 2;
            let tx = nv.x;
            let ty = nv.y + nv.height / 2;
            let mid_x = (sx + tx) / 2 + ((ei as i64 % 5) - 2) * 6;
            let points = if sy == ty {
                vec![[sx, sy], [tx, ty]]
            } else {
                vec![[sx, sy], [mid_x, sy], [mid_x, ty], [tx, ty]]
            };
            laid_edges.push(LaidOutEdge {
                id: e.id.clone(),
                points,
            });
        }
    }

    LaidOutGraph {
        width: total_w,
        height: max_h,
        nodes: laid_nodes,
        edges: laid_edges,
        algorithm: "vd-rust-sugiyama-v1".into(),
    }
}

fn barycenter(neighbors: &[usize], pos: &HashMap<usize, usize>) -> f64 {
    let mut sum = 0.0;
    let mut cnt = 0usize;
    for n in neighbors {
        if let Some(&p) = pos.get(n) {
            sum += p as f64;
            cnt += 1;
        }
    }
    if cnt == 0 {
        0.0
    } else {
        sum / (cnt as f64)
    }
}
