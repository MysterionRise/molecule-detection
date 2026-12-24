/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  // Stop `next dev` from writing an AGENTS.md into the source tree.
  agentRules: false,
  experimental: { agentUpgrade: false },
}

module.exports = nextConfig
