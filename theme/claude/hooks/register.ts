import type { Register, ThemeMessageRule, ThemeSetArgs } from 'claude-code'

import { makeColors } from './make-colors.js'

// Purple sketchbook: lavender paper by day, plum by night. The dark anchors
// match ../../palette.json (background, foreground, cursor); an installed
// plugin is copied on its own, so it cannot read that file.
const { theme, problems } = makeColors({
  label: 'Purple sketchbook',
  roles: { accent: '#7c4dcc', danger: '#c23b3b', success: '#3f8a4a', warning: '#c98a14', pro: '#b04fa8' },
  light: {
    gray: {
      anchors: {
        'surface-0': '#f1ecf7',
        'surface-1': '#f6f2fb',
        'surface-2': '#fcfaff',
        'text-primary': '#241d2e',
        'text-secondary': '#4a3f5a',
        'text-muted': '#62577a',
      },
    },
  },
  dark: {
    gray: {
      anchors: {
        'surface-0': '#1a1522',
        'surface-1': '#221c2c',
        'surface-2': '#2a2336',
        'surface-3': '#30283d',
        'text-primary': '#efe8fa',
        'text-secondary': '#cfc3e2',
        'text-muted': '#a99cbf',
      },
    },
  },
})

// The theme API takes generic fonts only; cursive is the closest to Comic Sans.
const bubble: ThemeMessageRule = { fontFamily: ['cursive'], radius: 16, paddingX: 14, paddingY: 10 }

const STYLE: ThemeSetArgs['style'] = {
  Text: { fontFamily: ['cursive'], fontSize: 15, lineHeight: 23 },
  Heading: { fontFamily: ['cursive'], fontWeight: 'bold' },
  UserMessage: [
    { ...bubble, backgroundColor: 'surface-2', borderColor: '#7c4dcc', borderWidth: 2, rotate: -0.6 },
    { ...bubble, backgroundColor: 'surface-2', borderColor: '#7c4dcc', borderWidth: 2, rotate: 0.6 },
  ],
  AssistantMessage: { ...bubble, backgroundColor: 'surface-1' },
  ToolUse: { fontFamily: ['cursive'], radius: 10 },
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const unpainted = problems.find(line => line.startsWith("Desktop won't paint"))

    if (unpainted !== undefined) {
      $.ui.log(unpainted)
    }
    try {
      const set = await $.theme.set({ colors: theme, style: STYLE })

      if (!set.isDrawn) {
        $.ui.status(set.reason)
      }
    } catch (error) {
      // Fall back to colors alone if this build refuses the style.
      $.ui.log(String(error))
      await $.theme.set({ colors: theme })
    }

    return next(e)
  })
}
