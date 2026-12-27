# Bounded literal-source lexer. TeX expansion remains the compiler's job.
# Input is comment/verbatim-masked text; events retain command opening lines.
# Process one record at a time. Only whitespace and unfinished arguments
# consume more records, leaving position at the next token on the last line.
function more(    continuation) {
    if ((getline continuation) <= 0) return 0
    text = continuation
    position = 1
    return 1
}
function space() {
    do {
        while (substr(text, position, 1) ~ /[[:space:]]/) position++
    } while (position > length(text) && more())
}
function argument(opening, closing,    start, depth, braces, ch) {
    position++
    depth = 1
    braces = 0
    value = ""
    do {
        start = position
        while (position <= length(text)) {
            ch = substr(text, position, 1)
            if (ch == "\\") { position += 2; continue }
            if (opening == "[" && ch == "{") braces++
            if (opening == "[" && ch == "}") braces--
            if (braces == 0 && ch == opening) depth++
            if (braces == 0 && ch == closing) depth--
            position++
            if (depth == 0) {
                value = value substr(text, start, position - start - 1)
                return 1
            }
        }
        value = value substr(text, start) " "
    } while (more())
    return 0
}
# Empty scopes are common in marked manuscripts (IDs, references, formulas).
# Only a scope enclosing a tracked event can affect the shell's graphics stack.
# Preserve unmatched boundaries because a group may span multiple input files.
function flush_groups(    i) {
    for (i = 1; i <= pending; i++) {
        printf "%d\topen\t-\n", opening_line[i]
        delete opening_line[i]
    }
    pending = 0
}
function emit(kind, value,    clean) {
    if (kind == "open") {
        opening_line[++pending] = start_line
        return
    }
    if (kind == "close" && pending) {
        delete opening_line[pending--]
        return
    }
    if (pending) flush_groups()
    clean = value
    sub(/^[[:space:]]+/, "", clean)
    sub(/[[:space:]]+$/, "", clean)
    printf "%d\t%s\t%s\n", start_line, kind, clean
}
{
    text = $0
    position = 1
    while (match(substr(text, position), /[\\{}]/)) {
        position += RSTART - 1
        start_line = NR
        ch = substr(text, position, 1)
        position++
        if (ch == "{" || ch == "}") {
            emit(ch == "{" ? "open" : "close", "-")
            continue
        }
        start = position
        while (substr(text, position, 1) ~ /[[:alpha:]@]/) position++
        command = substr(text, start, position - start)
        if (command == "") { position++; continue }
        if (command ~ /^(begingroup|bgroup|endgroup|egroup)$/) {
            emit(command ~ /^(begingroup|bgroup)$/ ? "open" : "close", "-")
            continue
        }
        if (command == "printbibliography") { emit(command, "-"); continue }
        if (command !~ /^(graphicspath|includegraphics|input|include|addbibresource|bibliography|RequirePackageWithOptions|RequirePackage|usepackage|LoadClassWithOptions|LoadClass|documentclass|bibliographystyle|begin|end)$/) continue
        if (command == "includegraphics" && substr(text, position, 1) == "*") position++
        space()
        if (substr(text, position, 1) == "[") {
            if (!argument("[", "]")) { emit("unsupported", command); break }
            space()
        }
        if (substr(text, position, 1) != "{") { emit("unsupported", command); continue }
        if (!argument("{", "}")) { emit("unsupported", command); break }
        if (command == "begin" || command == "end")
            emit(command == "begin" ? "open" : "close", "-")
        else emit(command, value)
    }
}
END { flush_groups() }
