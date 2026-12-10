import next from "eslint-config-next/core-web-vitals";

const config = [
  ...next,
  {
    ignores: [".next/**", "node_modules/**", "next-env.d.ts", "public/**"],
  },
  {
    rules: {
      "@next/next/no-img-element": "off",
      // We do not enable the React Compiler. Syncing external state (loaded
      // user/workspace data) into editable local form state is intentional.
      "react-hooks/set-state-in-effect": "off",
    },
  },
];

export default config;
