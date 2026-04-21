"""Quick manual test for _fix_optional_variable_scoping."""
import sys
sys.path.insert(0, ".")
from core.guaranteed_post_llm_validation import GuaranteedPostLLMValidation

v = GuaranteedPostLLMValidation()

# Test idempotency
code = (
    "try {\n"
    "    Optional<Account> account = repository.findById(id);\n"
    "} catch (Exception e) {\n"
    "    logger.error(e);\n"
    "}\n"
    "Account result = account.get();"
)
r1 = v._fix_optional_variable_scoping(code)
r2 = v._fix_optional_variable_scoping(r1)
print("Idempotent:", r1 == r2)

# Test clean code preservation
clean = "public void doStuff() {\n    String name = \"hello\";\n    System.out.println(name);\n}"
result = v._fix_optional_variable_scoping(clean)
print("Clean preserved:", result == clean)

# Test empty string
empty = v._fix_optional_variable_scoping("")
print("Empty preserved:", empty == "")

# Test no reference after catch (should NOT hoist)
no_ref = (
    "try {\n"
    "    Optional<Account> account = repository.findById(id);\n"
    "    account.get();\n"
    "} catch (Exception e) {\n"
    "    logger.error(e);\n"
    "}"
)
result_no_ref = v._fix_optional_variable_scoping(no_ref)
print("No ref preserved:", result_no_ref == no_ref)

# Test multiple Optional declarations
multi = (
    "try {\n"
    "    Optional<Account> account = repo.findById(id);\n"
    "    Optional<User> user = repo.findUser(uid);\n"
    "} catch (Exception e) {\n"
    "    logger.error(e);\n"
    "}\n"
    "account.get();\n"
    "user.get();"
)
result_multi = v._fix_optional_variable_scoping(multi)
print("\n=== MULTI ===")
print(result_multi)
print("Multi modified:", result_multi != multi)
