# Vendor Directory Location Patterns

## PHP Composer Packages (vendor/)

### Standard PSR-4 Structure
Most modern PHP packages follow PSR-4 autoloading:
```
vendor/
└── vendor-name/
    └── package-name/
        ├── src/           # Main source code (check here first)
        ├── tests/         # Package tests (useful for usage examples)
        ├── composer.json  # Package metadata and autoload config
        └── README.md      # Documentation
```

### Common Source Directories
- `src/` - Primary location (95% of packages)
- `lib/` - Alternative location (older packages)
- Root directory - Some small packages put classes at root

### Finding Class Files
1. Check `composer.json` for autoload PSR-4 mapping
2. Namespace usually maps to directory structure
3. Example: `VendorName\PackageName\ClassName` → `vendor/vendor-name/package-name/src/ClassName.php`

## Node.js NPM Packages (node_modules/)

### Standard Structure
```
node_modules/
└── package-name/
    ├── dist/          # Compiled/built output
    ├── src/           # Source TypeScript/ES6+
    ├── lib/           # CommonJS modules
    ├── index.js       # Main entry point
    ├── package.json   # Package metadata
    └── README.md      # Documentation
```

### Finding Entry Points
1. Check `package.json` "main" field for entry point
2. Check `package.json` "exports" for module exports
3. TypeScript definitions: Look for `.d.ts` files or `@types/` package
4. Common entry files: `index.js`, `dist/index.js`, `lib/index.js`

### Source vs Built Code
- `src/` - Original TypeScript/ES6+ source (most readable)
- `dist/` or `lib/` - Compiled JavaScript (may be minified)
- `.d.ts` files - TypeScript type definitions (excellent for API understanding)

## WordPress Composer Packages

### Standard Structure
```
vendor/
└── wp-phpunit/
    └── wp-phpunit/
        ├── includes/      # Core mock classes
        ├── src/          # Modern source
        └── bootstrap.php  # Test bootstrap
```

### WP_Mock Specific
- Main class: `vendor/10up/wp_mock/WP_Mock.php`
- Bootstrap: `vendor/10up/wp_mock/WP_Mock/Bootstrap.php`
- Functions: `vendor/10up/wp_mock/WP_Mock/Functions.php`

## Package Documentation Files

### Always Check These
1. `README.md` - Basic usage and API overview
2. `CHANGELOG.md` - Version changes and API updates
3. `docs/` directory - Extended documentation
4. Package's own `tests/` - Real usage examples

### When to Read Documentation
- When source code is unclear
- When getting "stuck" on implementation
- When method signatures aren't obvious
- To understand intended usage patterns
