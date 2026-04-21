"""Explore tree-sitter Java node structure for catch/throw/Optional patterns."""
import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

lang = Language(tsjava.language())
parser = Parser(lang)

source = b"""
public class Test {
    public void process() {
        try {
            doSomething();
        } catch (Exception e) {
            throw new RuntimeException(e);
        }

        try {
            doOther();
        } catch (Exception e) {
        }

        try {
            doThird();
        } catch (Exception e) {
            logger.error("failed", e);
        }

        throw new IllegalStateException("bad");

        if (result.isEmpty()) {
            handleEmpty();
        }

        if (result.isPresent()) {
            handlePresent();
        }
    }
}
"""

tree = parser.parse(source)
root = tree.root_node


def find_nodes(node, type_name):
    results = []
    if node.type == type_name:
        results.append(node)
    for child in node.children:
        results.extend(find_nodes(child, type_name))
    return results


catches = find_nodes(root, "catch_clause")
for i, c in enumerate(catches):
    body = c.child_by_field_name("body")
    print(f"catch {i}: body children types = {[ch.type for ch in body.children] if body else None}")
    if body:
        stmts = [ch for ch in body.children if ch.type not in ("{", "}")]
        print(f"  statement count: {len(stmts)}")
        for s in stmts:
            print(f"  stmt: type={s.type} text={s.text.decode()[:60]}")

throws = find_nodes(root, "throw_statement")
print(f"\nthrow_statement count: {len(throws)}")

methods = find_nodes(root, "method_declaration")
for m in methods:
    body = m.child_by_field_name("body")
    if body:
        print(f"\nMethod body direct children:")
        for c in body.children:
            print(f"  {c.type}")

# Check switch condition for resp
source2 = b"""
public class Test2 {
    public void handle() {
        switch (resp) {
            case NORMAL:
                break;
            case NOTFND:
                break;
        }
        switch (status) {
            case ACTIVE:
                break;
        }
    }
}
"""
tree2 = parser.parse(source2)
root2 = tree2.root_node
switches = find_nodes(root2, "switch_expression")
print(f"\nswitch_expression count: {len(switches)}")
for s in switches:
    cond = s.child_by_field_name("condition")
    if cond:
        print(f"  condition type: {cond.type}, text: {cond.text.decode()}")
        # Check inside parenthesized_expression
        for gc in cond.children:
            if gc.type == "identifier":
                print(f"    identifier: {gc.text.decode()}")

# Check switch_rule (for switch expressions with ->)
source3 = b"""
public class Test3 {
    public void handle() {
        switch (x) {
            case 1 -> doA();
            case 2 -> doB();
            case 3 -> doC();
        }
    }
}
"""
tree3 = parser.parse(source3)
root3 = tree3.root_node
switches3 = find_nodes(root3, "switch_expression")
print(f"\nswitch with arrow rules:")
for s in switches3:
    sb = [c for c in s.children if c.type == "switch_block"]
    if sb:
        print(f"  switch_block children: {[c.type for c in sb[0].children]}")
        rules = [c for c in sb[0].children if c.type == "switch_rule"]
        print(f"  switch_rule count: {len(rules)}")
