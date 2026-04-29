/** dependency-cruiser config for acp-dashboard frontend.
 *
 * Run locally:   npm run depcheck
 * Run in CI:     .github/workflows/acp-verifier.yml::frontend-depcheck
 *
 * Forbidden rules fail CI; warn rules surface in the report but don't block.
 * Tune by editing this file — see https://github.com/sverweij/dependency-cruiser
 */
module.exports = {
  forbidden: [
    {
      name: 'no-circular',
      severity: 'error',
      comment: 'Circular dependencies — refactor to break the cycle.',
      from: {},
      to: { circular: true },
    },
    {
      name: 'no-orphans',
      severity: 'warn',
      comment: 'File is not imported by anything (dead code or unwired feature).',
      from: {
        orphan: true,
        pathNot: [
          '(^|/)\\.[^/]+\\.(js|cjs|mjs|ts|cts|mts|json)$',
          '\\.d\\.ts$',
          '(^|/)tsconfig\\.json$',
          '(^|/)(babel|webpack|vite|rollup|jest|tailwind|postcss)\\.config\\.[^/]+$',
          '\\.(test|spec)\\.[jt]sx?$',
          '^src/main\\.[jt]sx?$',
          '^src/vite-env\\.d\\.ts$',
        ],
      },
      to: {},
    },
    {
      name: 'pages-not-from-pages',
      severity: 'warn',
      comment: 'Pages should be leaf modules — extract shared logic to hooks/ or components/.',
      from: { path: '^src/pages/' },
      to: { path: '^src/pages/' },
    },
    {
      name: 'no-deprecated-core',
      severity: 'warn',
      comment: 'Avoid deprecated Node core modules.',
      from: {},
      to: { dependencyTypes: ['deprecated'] },
    },
  ],
  options: {
    doNotFollow: { path: 'node_modules' },
    tsConfig: { fileName: 'tsconfig.json' },
    enhancedResolveOptions: {
      exportsFields: ['exports'],
      conditionNames: ['import', 'require', 'node', 'default'],
      mainFields: ['module', 'main', 'types', 'typings'],
    },
    reporterOptions: {
      dot: {
        collapsePattern: '^(node_modules|src/(api|components|pages|hooks))/[^/]+',
      },
      archi: {
        collapsePattern: '^src/(api|components|pages|hooks|store|utils|types)',
      },
    },
  },
};
