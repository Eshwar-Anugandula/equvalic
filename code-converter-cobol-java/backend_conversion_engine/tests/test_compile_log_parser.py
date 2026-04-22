from core.compile_log_parser import parse_compile_errors_from_log


def test_parse_compile_errors_from_log_strips_ansi_sequences():
    log_output = (
        "[\x1b[1;31mERROR\x1b[m] "
        "/workspace/project/src/main/java/com/example/CustomerRepository.java:[18,5] "
        "cannot find symbol\n"
        "[\x1b[1;31mERROR\x1b[m]   symbol:   class Optional\n"
        "[\x1b[1;31mERROR\x1b[m]   location: interface com.example.CustomerRepository\n"
    )

    errors = parse_compile_errors_from_log(log_output)

    assert len(errors) == 1
    assert errors[0]["file"].endswith("CustomerRepository.java")
    assert errors[0]["line"] == 18
    assert "cannot find symbol" in errors[0]["message"]
    assert "symbol: class Optional" in errors[0]["message"]

