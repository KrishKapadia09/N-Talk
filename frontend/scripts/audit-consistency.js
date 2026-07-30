#!/usr/bin/env node
/**
 * Consistency sweep — scans frontend/src for raw values that should be
 * design tokens instead (hardcoded hex colors, arbitrary px spacing,
 * arbitrary border-radius, arbitrary box-shadow).
 *
 * Run: node scripts/audit-consistency.js
 * (place this at frontend/scripts/audit-consistency.js)
 */
const fs = require('fs')
const path = require('path')

const SRC_DIR = path.join(__dirname, '..', 'src')
const CSS_EXT = ['.css']
const HEX_RE = /#[0-9a-fA-F]{3,8}\b/g
const PX_RADIUS_RE = /border-radius:\s*(\d+)px/g
const PX_SPACING_RE = /(margin|padding|gap):\s*(\d+)px/g
const RAW_SHADOW_RE = /box-shadow:\s*0\s+\d+px/g

// Values intentionally allowed as raw (icon sizes, 1px borders, etc.)
const ALLOW_PX = new Set(['0px', '1px', '2px'])

function walk(dir, results = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules') continue
      walk(full, results)
    } else if (CSS_EXT.includes(path.extname(entry.name))) {
      results.push(full)
    }
  }
  return results
}

function audit() {
  const files = walk(SRC_DIR)
  const issues = []

  for (const file of files) {
    if (file.endsWith('tokens.css')) continue // token defs are allowed raw values
    const content = fs.readFileSync(file, 'utf8')
    const rel = path.relative(SRC_DIR, file)

    let m
    while ((m = HEX_RE.exec(content))) {
      issues.push(`${rel}: raw hex color "${m[0]}" — use var(--color-*) or add to theme palette`)
    }
    while ((m = PX_RADIUS_RE.exec(content))) {
      if (!ALLOW_PX.has(m[1] + 'px')) {
        issues.push(`${rel}: raw border-radius ${m[1]}px — use var(--radius-*)`)
      }
    }
    while ((m = PX_SPACING_RE.exec(content))) {
      if (!ALLOW_PX.has(m[2] + 'px')) {
        issues.push(`${rel}: raw ${m[1]} ${m[2]}px — use var(--space-*)`)
      }
    }
    while ((m = RAW_SHADOW_RE.exec(content))) {
      issues.push(`${rel}: raw box-shadow — use var(--shadow-*)`)
    }
  }

  console.log(`Scanned ${files.length} CSS files.\n`)
  if (issues.length === 0) {
    console.log('✓ No raw-value drift found. Design system is consistent.')
    return
  }
  console.log(`Found ${issues.length} inconsistencies:\n`)
  issues.forEach(i => console.log(' - ' + i))
  process.exitCode = 1
}

audit()