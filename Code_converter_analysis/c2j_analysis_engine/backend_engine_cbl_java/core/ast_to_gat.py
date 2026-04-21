"""
AST to Graph Attention Network (GAT) Pipeline

This script:
1. Loads an AST from a JSON file (e.g., test_ast.json).
2. Builds a graph structure using PyTorch Geometric.
3. Trains an unsupervised GAT Autoencoder to generate node embeddings.
4. Saves the raw embeddings (node_embeddings.pt) for machine use.
5. Runs KMeans clustering and PageRank analysis.
6. Saves TWO reports:
   - 'graph_data_report.json': A full, large report for machine use (e.g., visualization).
   - 'agent_summary.json': A lightweight, token-efficient summary for AI agents.
"""

import torch
import torch.nn.functional as F
from torch.nn import Dropout, Linear
from torch_geometric.nn import GATConv
from torch_geometric.data import Data
from torch_geometric.utils import to_networkx

import json
from pathlib import Path
import argparse
import numpy as np
import networkx as nx
# We only import matplotlib for its color maps, not for plotting
import matplotlib.pyplot as plt
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from typing import Dict, List, Any, Optional
import warnings
from core.graph_visualization import visualize_from_report

# Suppress warnings from libraries
warnings.filterwarnings('ignore')

# --- Step 1: AST Node & GraphBuilder Classes ---

class ASTNode:
    """
    A simple node class to represent AST nodes from the JSON structure.
    This class provides the interface that GraphBuilder expects.
    """
    def __init__(self, type_name, children=None, metadata=None):
        self.type_name = type_name
        self.children = children if children is not None else []
        self.metadata = metadata if metadata is not None else {}


def dict_to_ast_node(ast_dict: Dict[str, Any]) -> Optional[ASTNode]:
    """
    Recursively converts a dictionary (from JSON) into ASTNode objects
    that GraphBuilder can traverse.
    
    Args:
        ast_dict: A dictionary representing an AST node with 'type' and 'children' keys.
        
    Returns:
        An ASTNode object with type_name and children attributes.
    """
    if not isinstance(ast_dict, dict):
        return None
    
    # Extract the node type (JSON uses 'type', we map it to 'type_name')
    node_type = ast_dict.get('type', 'unknown')
    
    # Extract metadata (line, column, text, etc.)
    metadata = {k: v for k, v in ast_dict.items() 
                if k not in ['type', 'children']}
    
    # Recursively convert children
    children = []
    if 'children' in ast_dict and isinstance(ast_dict['children'], list):
        for child_dict in ast_dict['children']:
            child_node = dict_to_ast_node(child_dict)
            if child_node:
                children.append(child_node)
    
    return ASTNode(type_name=node_type, children=children, metadata=metadata)


class GraphBuilder:
    """
    This class traverses your custom AST (e.g., from COBOL or SAS)
    and builds a graph representation for PyTorch Geometric (PyG).
    """
    def __init__(self):
        self.nodes: List[ASTNode] = []
        self.edges: List[List[int]] = []
        self.node_map: Dict[ASTNode, int] = {}  # Maps AST node object to its index
        self.node_type_vocab: Dict[str, int] = {}  # Vocabulary to map node types to indices
        self.current_id: int = 0

    def get_node_id(self, node: ASTNode) -> int:
        """Get or create a unique integer ID for an AST node."""
        if node not in self.node_map:
            self.node_map[node] = self.current_id
            self.nodes.append(node)
            self.current_id += 1
        return self.node_map[node]

    def get_type_id(self, node_type: str) -> int:
        """Get or create a unique integer ID for a node type string."""
        if node_type not in self.node_type_vocab:
            self.node_type_vocab[node_type] = len(self.node_type_vocab)
        return self.node_type_vocab[node_type]

    def traverse(self, node: ASTNode, parent_id: Optional[int] = None):
        """
        Recursively traverses your AST to build the graph.
        """
        if not node:
            return

        # Get a unique ID for the current node
        node_id = self.get_node_id(node)
        
        # Build vocabulary by getting type_id (this populates node_type_vocab)
        if hasattr(node, 'type_name'):
            self.get_type_id(node.type_name)
        
        # Add an edge from the parent to this node
        if parent_id is not None:
            self.edges.append([parent_id, node_id])

        # Visit all children
        if hasattr(node, 'children') and node.children:
            for child in node.children:
                self.traverse(child, parent_id=node_id)

    def get_graph_data(self) -> Optional[Data]:
        """
        Converts the collected nodes and edges into a PyG Data object.
        """
        num_nodes = len(self.nodes)
        num_types = len(self.node_type_vocab)
        
        if num_nodes == 0:
            print("Error: No nodes found in AST.")
            return None
        
        if num_types == 0:
            print("Error: No node types found in vocabulary. Make sure nodes have 'type_name' attribute.")
            return None
        
        # Create one-hot encoded feature vectors
        x = torch.zeros((num_nodes, num_types), dtype=torch.float)
        
        for i, node in enumerate(self.nodes):
            if not hasattr(node, 'type_name'):
                raise AttributeError(f"Node {node} is missing 'type_name' attribute.")
            
            type_id = self.get_type_id(node.type_name)
            x[i, type_id] = 1.0

        # Create edge index
        if not self.edges:
            edge_index = torch.empty((2, 0), dtype=torch.long)
        else:
            edge_index = torch.tensor(self.edges, dtype=torch.long).t().contiguous()

        data = Data(x=x, edge_index=edge_index)
        
        print("--- Graph Construction Complete ---")
        print(f"Total Nodes: {data.num_nodes}")
        print(f"Total Edges: {data.num_edges}")
        print(f"Number of Node Features (Vocab Size): {data.num_node_features}")
        print("-------------------------------------")
        
        return data


# --- Step 2: Define the GAT Model (Graph Autoencoder) ---

class UnsupervisedGAT(torch.nn.Module):
    """
    Unsupervised GAT model using an autoencoder approach.
    The encoder generates embeddings, and we use reconstruction loss for training.
    """
    def __init__(self, in_channels, hidden_channels, embedding_dim, num_heads=8):
        super().__init__()
        self.dropout = Dropout(p=0.6)
        
        # Encoder: GAT layers
        self.conv1 = GATConv(in_channels, hidden_channels,
                             heads=num_heads, dropout=0.6, concat=True)
        self.conv2 = GATConv(hidden_channels * num_heads, embedding_dim,
                             heads=1, dropout=0.6, concat=False)
        
        # Decoder: Reconstruct features from embeddings
        self.decoder = Linear(embedding_dim, in_channels)

    def encode(self, data: Data) -> torch.Tensor:
        """Encode graph to embeddings"""
        x, edge_index = data.x, data.edge_index
        
        x = self.dropout(x)
        x = F.elu(self.conv1(x, edge_index))
        x = self.dropout(x)
        # This is the final embedding vector, 'z'
        x = self.conv2(x, edge_index)
        
        return x

    def decode(self, z: torch.Tensor) -> torch.Tensor:
        """Decode embeddings back to features"""
        return self.decoder(z)

    def forward(self, data: Data) -> (torch.Tensor, torch.Tensor):
        """Forward pass: encode then decode"""
        z = self.encode(data)
        x_recon = self.decode(z)
        return x_recon, z


# --- Step 3: Helper Functions (Cluster, Analyze, Save) ---

def run_kmeans_clustering(embeddings: np.ndarray, n_clusters: Optional[int] = None) -> Dict[str, Any]:
    """
    Run KMeans clustering on the embeddings.
    """
    print(f"\n--- Running KMeans Clustering ---")
    
    if n_clusters is None:
        # Auto-determine cluster count (simple heuristic)
        # Ensure at least 1 cluster and at most 10 (or fewer if not enough nodes)
        n_clusters = min(10, max(1, len(embeddings) // 20))
    
    n_clusters = min(n_clusters, len(embeddings)) # Can't have more clusters than nodes
    
    if n_clusters == 0:
        print("Warning: 0 nodes to cluster.")
        return {'cluster_labels': [], 'n_clusters': 0}
        
    # Standardize embeddings
    scaler = StandardScaler()
    embeddings_scaled = scaler.fit_transform(embeddings)
    
    # Run KMeans
    kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    cluster_labels = kmeans.fit_predict(embeddings_scaled)
    
    print(f"Clustered {len(embeddings)} nodes into {n_clusters} clusters.")
    
    return {
        'cluster_labels': cluster_labels.tolist(),
        'n_clusters': n_clusters,
    }


def run_pagerank_analysis(builder: GraphBuilder) -> Dict[str, Any]:
    """
    Run PageRank analysis on the graph to identify important nodes.
    """
    print(f"\n--- Running PageRank Analysis ---")
    
    # Create NetworkX graph
    G = nx.DiGraph()
    G.add_edges_from(builder.edges)
    
    if G.number_of_nodes() == 0:
        print("Cannot run PageRank on an empty graph.")
        return {'pagerank_scores': {}, 'top_nodes': []}

    # Calculate PageRank
    pagerank_scores = nx.pagerank(G, alpha=0.85, max_iter=100)
    
    # Get top nodes
    sorted_nodes = sorted(pagerank_scores.items(), key=lambda x: x[1], reverse=True)
    top_nodes = sorted_nodes[:min(20, len(sorted_nodes))]
    
    # Map to node types
    top_node_info = []
    for node_id, score in top_nodes:
        if node_id < len(builder.nodes): # Safety check
            node = builder.nodes[node_id]
            node_type = node.type_name if hasattr(node, 'type_name') else 'unknown'
            top_node_info.append({
                'node_id': int(node_id),
                'node_type': node_type,
                'pagerank_score': float(score)
            })
    
    print(f"Top 10 most important nodes by PageRank:")
    for i, info in enumerate(top_node_info[:10], 1):
        print(f"  {i}. Node {info['node_id']} ({info['node_type']}): {info['pagerank_score']:.6f}")
    
    return {
        'pagerank_scores': {str(k): float(v) for k, v in pagerank_scores.items()},
        'top_nodes': top_node_info,
    }

def save_full_machine_report(
    builder: GraphBuilder, 
    clustering_results: Dict[str, Any], 
    pagerank_results: Dict[str, Any],
    output_path: Path, 
    project_name: str
):
    """
    Saves the FULL, detailed report for machine-to-machine use
    (e.g., for the visualization script). This is the large file.
    """
    print(f"\n--- Saving Full Machine Report ---")
    
    # --- Build Full Node Map ---
    node_details = []
    for i, node in enumerate(builder.nodes):
        node_type = node.type_name if hasattr(node, 'type_name') else 'unknown'
        cluster_id = clustering_results['cluster_labels'][i]
        pagerank_score = pagerank_results['pagerank_scores'].get(str(i), 0.0)
        
        node_detail = {
            'node_id': i,
            'type': node_type,
            'cluster_id': int(cluster_id),
            'pagerank_score': float(pagerank_score),
            'metadata': node.metadata if hasattr(node, 'metadata') else {}
        }
        node_details.append(node_detail)
    
    # --- Assemble Final Report ---
    report = {
        'project_name': project_name,
        'analysis_timestamp': Path().cwd().as_posix(),
        'graph_summary': {
            'total_nodes': len(builder.nodes),
            'total_edges': len(builder.edges),
            'edges': builder.edges,  # <-- The large edge list
            'num_node_types': len(builder.node_type_vocab),
            'node_types_vocabulary': builder.node_type_vocab
        },
        'analysis_summary': {
            'clustering_report': clustering_results,
            'centrality_report': pagerank_results
        },
        'node_map': node_details # <-- The large node map
    }
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    print(f"Full machine report saved to: {output_path}")

def save_lightweight_agent_summary(
    builder: GraphBuilder, 
    clustering_results: Dict[str, Any], 
    pagerank_results: Dict[str, Any],
    output_path: Path, 
    project_name: str
):
    """
    Saves the LIGHTWEIGHT, token-efficient summary for AI agents.
    This report contains NO large lists of nodes or edges.
    """
    print(f"\n--- Saving Lightweight Agent Summary ---")

    # --- Build Cluster Summaries ---
    cluster_summaries = {}
    n_clusters = clustering_results['n_clusters']
    cluster_labels = clustering_results['cluster_labels']
    
    for cluster_id in range(n_clusters):
        cluster_nodes = [i for i, c in enumerate(cluster_labels) if c == cluster_id]
        if not cluster_nodes:
            cluster_summaries[str(cluster_id)] = {'size': 0, 'dominant_node_types': "N/A"}
            continue
            
        cluster_types = {}
        for node_id in cluster_nodes:
            node_type = builder.nodes[node_id].type_name
            cluster_types[node_type] = cluster_types.get(node_type, 0) + 1
        
        # Get top 3 types as a simple string
        top_types = sorted(cluster_types.items(), key=lambda x: x[1], reverse=True)[:3]
        dominant_types_str = ", ".join([f"{t[0]} (x{t[1]})" for t in top_types])

        cluster_summaries[str(cluster_id)] = {
            'size': len(cluster_nodes),
            'dominant_node_types': dominant_types_str
        }
    
    # --- Get Top 10 Central Nodes (Lightweight) ---
    top_central_nodes_summary = []
    for node in pagerank_results['top_nodes'][:10]:
        top_central_nodes_summary.append({
            "node_id": node['node_id'],
            "node_type": node['node_type'],
            "pagerank_score": round(node['pagerank_score'], 6)
        })

    # --- Assemble Final Agent Report ---
    agent_summary = {
        'project_name': project_name,
        'graph_summary': {
            'total_nodes': len(builder.nodes),
            'total_edges': len(builder.edges),
            'num_node_types': len(builder.node_type_vocab)
        },
        'analysis_summary': {
            'clustering_report': {
                'n_clusters': n_clusters,
                'cluster_summaries': cluster_summaries
            },
            'centrality_report': {
                'top_10_central_nodes': top_central_nodes_summary
            }
        }
    }
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(agent_summary, f, indent=2, ensure_ascii=False)
    
    print(f"Lightweight agent summary saved to: {output_path}")

# --- Step 4: Programmatic Pipeline Function ---

def process_ast_to_gat(
    ast_file_path: Path,
    project_name: str,
    output_dir: Optional[Path] = None,
    embedding_dim: int = 64,
    hidden_channels: int = 32,
    num_heads: int = 8,
    epochs: int = 200,
    n_clusters: Optional[int] = None
) -> Dict[str, Any]:
    """
    Process AST file through GAT pipeline programmatically.
    """
    try:
        # Determine output directory
        if output_dir is None:
            output_dir = ast_file_path.parent
        output_dir.mkdir(parents=True, exist_ok=True)
        
        print(f"=== AST to GAT Pipeline ===")
        print(f"Project: {project_name}")
        print(f"AST File: {ast_file_path}")
        print(f"Output Directory: {output_dir}")
        print("=" * 50)
        
        # --- Step 1: Load AST ---
        print(f"\n--- Step 1: Loading AST ---")
        if not ast_file_path.exists():
            raise FileNotFoundError(f"AST file not found: {ast_file_path}")
        
        with open(ast_file_path, 'r', encoding='utf-8') as f:
            ast_dict = json.load(f)
        
        root_node = dict_to_ast_node(ast_dict)
        if not root_node:
            raise ValueError("Failed to convert AST dictionary to node structure.")
        
        print(f"Successfully loaded AST. Root node type: {root_node.type_name}")
        
        # --- Step 2: Build Graph ---
        print(f"\n--- Step 2: Building Graph Structure ---")
        builder = GraphBuilder()
        builder.traverse(root_node)
        graph_data = builder.get_graph_data()
        
        if not graph_data:
            raise ValueError("Failed to build graph data.")
        
        # --- Step 3: Train Unsupervised GAT ---
        print(f"\n--- Step 3: Training Unsupervised GAT Model ---")
        
        model = UnsupervisedGAT(
            in_channels=graph_data.num_node_features,
            hidden_channels=hidden_channels,
            embedding_dim=embedding_dim,
            num_heads=num_heads
        )
        
        optimizer = torch.optim.Adam(model.parameters(), lr=0.01, weight_decay=5e-4)
        
        print(f"Training for {epochs} epochs to generate embeddings...")
        model.train()
        for epoch in range(epochs):
            optimizer.zero_grad()
            x_recon, z = model(graph_data)
            
            # Reconstruction loss (compare decoded features to original)
            loss = F.mse_loss(x_recon, graph_data.x)
            
            loss.backward()
            optimizer.step()
            
            if (epoch + 1) % 50 == 0 or epoch == 0:
                print(f'Epoch {epoch+1:03d}, Loss: {loss.item():.4f}')
        
        # Extract final embeddings
        model.eval()
        with torch.no_grad():
            embeddings_tensor = model.encode(graph_data)
            embeddings_np = embeddings_tensor.cpu().numpy()
        
        print(f"Generated embeddings: shape {embeddings_np.shape}")

        # --- Step 4: Run KMeans Clustering ---
        clustering_results = run_kmeans_clustering(embeddings_np, n_clusters)
        
        # --- Step 5: Run PageRank Analysis ---
        pagerank_results = run_pagerank_analysis(builder)
        
        # --- Step 6: Save Outputs ---
        print(f"\n--- Step 6: Saving Outputs ---")
        
        # 1. Save raw embeddings tensor (for machine use)
        embeddings_path = output_dir / "node_embeddings.pt"
        torch.save(embeddings_tensor, embeddings_path)
        print(f"Raw embeddings tensor saved to: {embeddings_path}")

        # 2. Save full machine report (for visualization)
        # ** This is the large file **
        full_report_path = output_dir / "graph_data_report.json"
        save_full_machine_report(builder, clustering_results, 
                                 pagerank_results, full_report_path, project_name)

        # 3. Generate graph visualization from the full report
        print(f"\n--- Step 7: Creating Graph Visualization ---")
        try:
            viz_path = output_dir / "source_ast_graph.png"
            visualize_from_report(full_report_path, viz_path, max_nodes=200)
            if viz_path.exists():
                print(f"Graph visualization created successfully")
        except Exception as e:
            print(f"Warning: Failed to create graph visualization: {e}")
            import traceback
            traceback.print_exc()
            # Continue even if visualization fails
            viz_path = None

        # 4. Save lightweight agent summary (for LLM)
        # ** This is the NEW, small file for the agent **
        agent_summary_path = output_dir / "agent_summary.json"
        save_lightweight_agent_summary(builder, clustering_results, 
                                       pagerank_results, agent_summary_path, project_name)

        result = {
            'success': True,
            'project_name': project_name,
            'output_files': {
                'agent_summary': str(agent_summary_path),
                'full_machine_report': str(full_report_path),
                'embeddings_tensor': str(embeddings_path)
            },
            'statistics': {
                'num_nodes': graph_data.num_nodes,
                'num_edges': graph_data.num_edges,
                'num_node_types': len(builder.node_type_vocab),
                'embedding_dim': embedding_dim,
                'num_clusters': clustering_results['n_clusters']
            }
        }
        
        # Add visualization path if it was created
        if viz_path and viz_path.exists():
            result['output_files']['graph_visualization'] = str(viz_path)
        
        print(f"\n{'=' * 50}")
        print("=== Pipeline Complete ===")
        print(f"Output files saved to: {output_dir}")
        print(f"  - {embeddings_path.name} (For machine use)")
        print(f"  - {full_report_path.name} (For visualization script)")
        if viz_path and viz_path.exists():
            print(f"  - {viz_path.name} (Graph visualization)")
        print(f"  - {agent_summary_path.name} (For AI Agent)")
        print("=" * 50)
        
        return result
        
    except Exception as e:
        error_msg = f"Error in AST to GAT pipeline: {e}"
        print(f"ERROR: {error_msg}")
        import traceback
        traceback.print_exc()
        return {
            'success': False,
            'error': error_msg
        }


# --- Step 5: Command-Line Interface (CLI) ---

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='AST to GAT Pipeline')
    parser.add_argument('--project_name', type=str, required=True,
                        help='Name of the project (used for input/output paths)')
    parser.add_argument('--ast_file', type=str, default=None,
                        help='Path to AST JSON file (default: output/project_name/project_name_ast.json)')
    parser.add_argument('--output_dir', type=str, default=None,
                        help='Output directory (default: output/project_name)')
    parser.add_argument('--embedding_dim', type=int, default=64,
                        help='Dimension of embeddings (default: 64)')
    parser.add_argument('--hidden_channels', type=int, default=32,
                        help='Hidden channels for GAT (default: 32)')
    parser.add_argument('--num_heads', type=int, default=8,
                        help='Number of attention heads (default: 8)')
    parser.add_argument('--epochs', type=int, default=200,
                        help='Number of training epochs (default: 200)')
    parser.add_argument('--n_clusters', type=int, default=None,
                        help='Number of clusters for KMeans (default: auto-detect)')
    
    args = parser.parse_args()
    
    # --- Determine paths ---
    base_dir = Path(__file__).parent 
    
    if args.output_dir:
        output_dir = Path(args.output_dir)
    else:
        output_dir = base_dir / "output" / args.project_name
    
    if args.ast_file:
        ast_file_path = Path(args.ast_file)
    else:
        # Default path logic
        ast_file_path = output_dir / f"{args.project_name}_ast.json"
        
        # Fallback for your original filename
        if not ast_file_path.exists():
            fallback_path = output_dir / "test_ast.json"
            if fallback_path.exists():
                ast_file_path = fallback_path
            
    if not ast_file_path.exists():
        print(f"Error: Could not find AST file.")
        print(f"Checked for: {ast_file_path}")
        if not args.ast_file:
             print(f"Also checked fallback: {output_dir / 'test_ast.json'}")
        print("Please specify the correct path using --ast_file")
        exit(1)

    # --- Call the programmatic function ---
    result = process_ast_to_gat(
        ast_file_path=ast_file_path,
        project_name=args.project_name,
        output_dir=output_dir,
        embedding_dim=args.embedding_dim,
        hidden_channels=args.hidden_channels,
        num_heads=args.num_heads,
        epochs=args.epochs,
        n_clusters=args.n_clusters
    )
    
    if not result['success']:
        print("Pipeline failed to complete.")
        exit(1)