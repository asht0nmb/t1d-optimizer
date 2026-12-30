/** @type {import('next').NextConfig} */
const nextConfig = {
  // Keep `next dev` from writing an AGENTS.md; this repo has its own rules.
  agentRules: false,
  devIndicators: false,
  serverExternalPackages: ["pg"],
};

export default nextConfig;
