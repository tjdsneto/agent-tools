---
name: vendor-inspector
description: Automatically verify third-party package APIs by reading actual source code from vendor/ or node_modules/ directories. This skill should trigger when working with Composer or npm dependencies, especially during test writing, to prevent hallucinating method signatures, class structures, or API usage patterns.
---

# Vendor Inspector

## Overview

Prevent hallucinations when using third-party dependencies by verifying actual source code before implementation. Auto-trigger when working with packages from vendor/ (Composer) or node_modules/ (npm), particularly when writing tests or extending library functionality.

## When This Skill Activates

Automatically use this skill when:
- Writing unit tests with mocking libraries (WP_Mock, PHPUnit, Mockery, Jest, etc.)
- Implementing features using third-party packages
- Getting method signature errors or "method does not exist" errors
- Extending classes from vendor packages
- Using unfamiliar package APIs
- Debugging type errors from dependencies

## Core Workflow

### 1. Identify the Dependency
When using code from a third-party package, first identify:
- Package name (e.g., `10up/wp_mock`, `mockery/mockery`, `react`)
- Specific class, function, or API being used
- Whether it's PHP (vendor/) or JavaScript (node_modules/)

### 2. Locate Source Files

Use available tools to find the actual implementation:

**Option A: Use find_class.sh script**
```bash
scripts/find_class.sh ClassName php
scripts/find_class.sh FunctionName js
```

**Option B: Use Glob/Grep directly**
```bash
# PHP classes
pattern: "class ClassName"
glob: "vendor/package-name/**/*.php"

# JavaScript exports
pattern: "export (class|function) Name"
glob: "node_modules/package-name/**/*.{js,ts}"
```

Consult `references/vendor-locations.md` for standard package directory structures.

### 3. Read Source Code
**Always read the actual source file first.** Use Read tool to examine:
- Class definition and inheritance
- Method signatures (parameters, types, return types, visibility)
- Constructor requirements
- Static vs instance methods
- PHPDoc/JSDoc comments

**For large files (>1000 lines):** If the file is too large and only a specific method is needed, use `scripts/show_method.sh` to extract just that method with context to save tokens.

### 4. Verify Usage Patterns
If method signatures aren't immediately clear:
- Check the package's own test files for usage examples
- Look at `references/common-patterns.md` for known patterns
- Read package README.md or documentation (only when stuck)

### 5. Implement Based on Reality
Write code using the verified API from actual source files, not assumptions.

## Common Scenarios

### Scenario: Writing Tests with WP_Mock
**Trigger:** User asks to "write tests" or "fix the tests" involving WordPress functions

**Process:**
1. Locate WP_Mock main class: `vendor/10up/wp_mock/WP_Mock.php`
2. Read method signatures for `userFunction()`, `passthruFunction()`, etc.
3. Verify parameter structure and options
4. Write test using verified API

### Scenario: Using a Mocking Library
**Trigger:** Creating mock objects in tests

**Process:**
1. Find the mock library class (e.g., `Mockery::class`, `WP_Mock`)
2. Read available methods and their signatures
3. Check parameter types and required/optional args
4. Implement mocking with correct syntax

### Scenario: Extending a Package Class
**Trigger:** Extending or implementing from vendor code

**Process:**
1. Locate parent class in vendor directory
2. Read protected/public method availability
3. Check constructor signature
4. Verify abstract methods requiring implementation
5. Extend based on actual structure

## Best Practices

### Always:
- Read vendor source before writing implementation code
- Verify method signatures, not assume them
- Check parameter order and types
- Confirm static vs instance methods
- Look at package tests for usage examples when unclear

### Never:
- Assume method names without verification
- Guess parameter structure or order
- Skip source verification when getting errors
- Ignore type hints in source code
- Rely only on external documentation

## Using Scripts

### find_class.sh
Quickly locate class/function definitions:
```bash
scripts/find_class.sh WP_Mock php ./
scripts/find_class.sh useState js ./
```

### show_method.sh
Extract a specific method from a large file (token-saving fallback):
```bash
scripts/show_method.sh vendor/path/to/LargeClass.php methodName
```
Use only when the source file is too large (>1000 lines) to read entirely. Always prefer reading the full source file.

## Using References

### vendor-locations.md
Standard directory structures for finding source files in:
- Composer packages (PSR-4 structure)
- npm packages (main/exports fields)
- WordPress testing packages
- Where to find documentation

### common-patterns.md
Known usage patterns for frequently used packages:
- WP_Mock API patterns
- PHPUnit and Mockery syntax
- Laravel testing patterns
- Jest and Vue Test Utils
- Common mistakes and corrections

Consult when implementing with familiar but forgotten APIs.

## Progressive Disclosure

1. **Start simple:** Use Glob to find the class file
2. **Read source:** Use Read on the located file (always prefer this)
3. **Large files:** If file >1000 lines, use show_method.sh for specific method
4. **If unclear:** Check package's test directory for examples
5. **If still stuck:** Read package README.md or documentation files
6. **For complex APIs:** Consult references/common-patterns.md

## Success Indicators

Skill is working when:
- Code compiles/runs on first attempt
- No "method does not exist" errors
- Test syntax matches library's actual API
- Type hints align with source code
- Implementation follows library patterns
