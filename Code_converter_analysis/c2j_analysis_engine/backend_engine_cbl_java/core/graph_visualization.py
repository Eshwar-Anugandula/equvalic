"""
Graph Visualization from Machine Report

This script:
1. Loads the 'graph_data_report.json' (full machine report).
2. Reconstructs the graph structure from the 'node_map' and 'edges' in the report.
3. Generates a 'source_ast_graph.png' visualization.
4. Color-codes the nodes based on the 'cluster_id' found in the report.
"""

import json
import networkx as nx
import matplotlib.pyplot as plt
from pathlib import Path
import argparse
import warnings

# Suppress warnings
warnings.filterwarnings('ignore')

def visualize_from_report(report_path: Path, output_path: Path, max_nodes=200):
    """
    Generates a color-coded graph visualization from a machine report.
    """
    print(f"--- Loading Machine Report from: {report_path} ---")
    if not report_path.exists():
        print(f"Error: Report file not found at {report_path}")
        return

    with open(report_path, 'r', encoding='utf-8') as f:
        report = json.load(f)

    # --- Reconstruct Graph from Report ---
    G = nx.DiGraph()
    
    node_map = report.get('node_map', [])
    graph_summary = report.get('graph_summary', {})
    edges = graph_summary.get('edges', [])
    
    if not node_map or not edges:
        print("Error: Report is missing 'node_map' or 'graph_summary.edges'.")
        return

    print(f"Reconstructing graph with {len(node_map)} nodes and {len(edges)} edges...")

    # --- Prepare Node Colors and Labels ---
    # Updated path: clustering_report is now the full clustering_results dict
    clustering_report = report.get('analysis_summary', {}).get('clustering_report', {})
    n_clusters = clustering_report.get('n_clusters', 1)
    
    # Generate a list of colors
    colors = plt.cm.get_cmap('rainbow', n_clusters)
    node_colors = []
    node_labels = {}

    for node in node_map:
        node_id = node['node_id']
        node_type = node.get('type', 'unknown')
        cluster_id = node.get('cluster_id', 0)
        
        # Create label: "ID\n(TYPE)\nCluster: C"
        label = f"{node_id}\n({node_type[:20]})\nCluster: {cluster_id}"
        color = colors(cluster_id / max(1, n_clusters - 1))
        
        G.add_node(node_id, label=label, cluster=cluster_id)
        node_labels[node_id] = label
        node_colors.append(color)

    # Add all edges
    G.add_edges_from(edges)

    # --- Handle Large Graphs ---
    if len(G.nodes) > max_nodes:
        print(f"Graph has {len(G.nodes)} nodes. Sampling {max_nodes} most central nodes...")
        # Get centrality scores from the report
        # Updated path: centrality_report is now the full pagerank_results dict
        centrality_report = report.get('analysis_summary', {}).get('centrality_report', {})
        top_nodes_list = centrality_report.get('top_nodes', [])
        
        # Extract pagerank scores from top_nodes
        pagerank_scores = {
            int(n['node_id']): n['pagerank_score'] 
            for n in top_nodes_list
        }
        # Fallback if we don't have enough nodes in top_nodes, calculate PageRank
        if len(pagerank_scores) < max_nodes:
            print("Calculating PageRank for all nodes...")
            pagerank_scores = nx.pagerank(G)

        top_nodes = sorted(pagerank_scores.items(), key=lambda x: x[1], reverse=True)[:max_nodes]
        top_node_ids = [node_id for node_id, _ in top_nodes]
        
        # Create subgraph
        G = G.subgraph(top_node_ids)
        
        # Filter labels and colors
        node_labels = {n: node_labels[n] for n in G.nodes() if n in node_labels}
        node_colors = [c for i, c in enumerate(node_colors) if i in G.nodes()]

    # --- Draw Graph ---
    print(f"Visualizing {len(G.nodes)} nodes and {len(G.edges)} edges...")
    
    # Use hierarchical layout (if graphviz is installed)
    pos = None
    try:
        pos = nx.drawing.nx_pydot.graphviz_layout(G, prog='dot')
        print("Using 'dot' (hierarchical) layout.")
    except ImportError:
        print("Graphviz not found. Using spring_layout. For a better hierarchical view, install 'pydot' and 'graphviz'.")
        pos = nx.spring_layout(G, k=1, iterations=50, seed=42)

    plt.figure(figsize=(20, 16))
    
    nx.draw_networkx_nodes(G, pos, node_color=node_colors, node_size=3000, alpha=0.8)
    nx.draw_networkx_edges(G, pos, edge_color='gray', arrows=True, arrowsize=10, alpha=0.3, width=0.5)
    nx.draw_networkx_labels(G, pos, node_labels, font_size=6, font_weight='bold')
    
    plt.title(f"AST Graph Visualization (Colored by Cluster)", fontsize=16, fontweight='bold')
    plt.axis('off')
    plt.tight_layout()
    
    # Save figure
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
    
    print(f"Graph visualization saved to: {output_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Visualize GAT Report')
    parser.add_argument('--report_file', type=str,
                        default='output/project_name/graph_data_report.json',
                        help='Path to the machine report JSON file (graph_data_report.json).')
    parser.add_argument('--output_file', type=str,
                        default='output/project_name/source_ast_graph.png',
                        help='Path to save the output PNG file.')
    parser.add_argument('--max_nodes', type=int, default=200,
                        help='Max nodes to render in visualization (default: 200).')
    
    args = parser.parse_args()
    
    report_path = Path(args.report_file)
    output_path = Path(args.output_file)
    
    visualize_from_report(report_path, output_path, args.max_nodes)