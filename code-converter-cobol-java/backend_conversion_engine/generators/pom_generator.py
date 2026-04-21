"""
Maven POM file generator
Generates parent and module POM files
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set


def _ordered_modules_for_parent(
    modules: List[Dict[str, Any]],
    *,
    inter_module_deps: Optional[Dict[str, Set[str]]] = None,
) -> List[Dict[str, Any]]:
    """Order ``<modules>`` for the reactor: shared → util → programs (topo) → main.

    When *inter_module_deps* is provided (mapping module name → set of module
    names it depends on), program-specific modules are topologically sorted
    so that dependencies are built before dependents.  This prevents Maven
    "Could not find artifact" errors when one program module depends on another.
    """
    if not modules:
        return []

    # Partition into buckets
    shared = []
    util = []
    main = []
    programs = []
    for entry in modules:
        name = entry.get("name") or ""
        if name == "shared-module":
            shared.append(entry)
        elif name == "util-module":
            util.append(entry)
        elif name == "main-module":
            main.append(entry)
        else:
            programs.append(entry)

    # Topological sort of program modules if dependency info is available
    if inter_module_deps and len(programs) > 1:
        prog_names = [p["name"] for p in programs]
        name_to_entry = {p["name"]: p for p in programs}

        # Build adjacency: dep -> [modules that depend on dep]
        adj: Dict[str, List[str]] = {n: [] for n in prog_names}
        in_deg: Dict[str, int] = {n: 0 for n in prog_names}
        for mod_name in prog_names:
            for dep in inter_module_deps.get(mod_name, set()):
                if dep in adj:
                    adj[dep].append(mod_name)
                    in_deg[mod_name] += 1

        # Kahn's algorithm (stable: alphabetical tie-breaking)
        queue = sorted([n for n in prog_names if in_deg[n] == 0])
        sorted_names: List[str] = []
        while queue:
            node = queue.pop(0)
            sorted_names.append(node)
            for neighbor in sorted(adj[node]):
                in_deg[neighbor] -= 1
                if in_deg[neighbor] == 0:
                    queue.append(neighbor)
            queue.sort()

        # Append any remaining (cycle) in alphabetical order
        for n in sorted(prog_names):
            if n not in sorted_names:
                sorted_names.append(n)

        programs = [name_to_entry[n] for n in sorted_names]
    else:
        programs.sort(key=lambda e: e.get("name", ""))

    return shared + util + programs + main


class PomGenerator:
    """Generates Maven POM files"""
    
    def __init__(self, template_renderer, config: dict):
        """
        Initialize POM generator
        
        Args:
            template_renderer: Template renderer instance
            config: Generation configuration
        """
        self.template = template_renderer
        self.config = config
    
    def generate_parent_pom(self, architecture: dict) -> str:
        """
        Generate parent POM file
        
        Args:
            architecture: Unified architecture data
        
        Returns:
            Parent POM XML content
        """
        raw_modules = architecture.get("modules", [])

        # Build inter-module dependency map from module definitions
        inter_module_deps = self._build_inter_module_deps(raw_modules)

        context = {
            'group_id': self.config['project']['group_id'],
            'artifact_id': self.config['project']['name'],
            'version': self.config['project']['version'],
            'java_version': self.config['java']['version'],
            'spring_boot_version': self.config['spring_boot']['version'],
            'lombok_version': self.config.get('lombok', {}).get('version', '1.18.44'),
            'modules': _ordered_modules_for_parent(
                raw_modules, inter_module_deps=inter_module_deps,
            ),
        }
        
        return self.template.render('pom/parent_pom.xml.j2', context)

    def _build_inter_module_deps(
        self, modules: List[Dict[str, Any]]
    ) -> Dict[str, Set[str]]:
        """Extract inter-module dependencies from module definitions.

        Scans each module's ``dependencies`` list for sibling module artifacts
        and also checks ``callees`` / ``service_dependencies`` for cross-program
        references.
        """
        group_id = self.config['project']['group_id']
        module_names = {m.get("name", "") for m in modules}
        deps: Dict[str, Set[str]] = {}

        for mod in modules:
            name = mod.get("name", "")
            mod_deps: Set[str] = set()

            # Explicit dependencies
            for dep in mod.get("dependencies", []):
                aid = dep.get("artifactId", "")
                if aid in module_names and aid != name:
                    mod_deps.add(aid)

            # Service dependencies / callees (inter-program CALL)
            for sd in mod.get("service_dependencies", []):
                dep_mod = sd.get("module") or sd.get("name", "")
                if dep_mod in module_names and dep_mod != name:
                    mod_deps.add(dep_mod)

            deps[name] = mod_deps

        return deps
    
    def generate_module_pom(self, module: dict) -> str:
        """
        Generate module POM file
        
        Args:
            module: Module definition
        
        Returns:
            Module POM XML content
        """
        # Add inter-module dependencies based on module hierarchy
        dependencies = module.get('dependencies', [])
        existing_artifacts = {d.get('artifactId') for d in dependencies}
        
        # util-module depends on shared-module (for DTOs and exceptions)
        if module['name'] == 'util-module' and 'shared-module' not in existing_artifacts:
            dependencies.append({
                'groupId': self.config['project']['group_id'],
                'artifactId': 'shared-module',
                'version': self.config['project']['version']
            })
        
        # main-module depends on both shared-module and util-module
        if module['name'] == 'main-module':
            if 'shared-module' not in existing_artifacts:
                dependencies.append({
                    'groupId': self.config['project']['group_id'],
                    'artifactId': 'shared-module',
                    'version': self.config['project']['version']
                })
            if 'util-module' not in existing_artifacts:
                dependencies.append({
                    'groupId': self.config['project']['group_id'],
                    'artifactId': 'util-module',
                    'version': self.config['project']['version']
                })

        # Any other program-specific module (e.g. DATEDAYS-module) that
        # is not shared-module itself should depend on shared-module so
        # it can reference shared DTOs / ProgramContext classes.
        if (module['name'] not in ('shared-module', 'util-module', 'main-module')
                and 'shared-module' not in existing_artifacts):
            dependencies.append({
                'groupId': self.config['project']['group_id'],
                'artifactId': 'shared-module',
                'version': self.config['project']['version']
            })
        
        context = {
            'group_id': self.config['project']['group_id'],
            'parent_artifact_id': self.config['project']['name'],
            'parent_version': self.config['project']['version'],
            'artifact_id': module['name'],
            'module_name': module['name'],
            'dependencies': dependencies,
            'use_lombok': self.config['generation']['use_lombok'],
        }
        
        return self.template.render('pom/module_pom.xml.j2', context)
