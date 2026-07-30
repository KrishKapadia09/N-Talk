import { useEffect, useRef } from 'react'

/**
 * Fire-once confetti burst. No external dependency — plain canvas.
 * Usage: const fire = useConfetti(); fire() // e.g. after first upload
 */
export function useConfetti() {
  const canvasRef = useRef(null)

  useEffect(() => {
    const canvas = document.createElement('canvas')
    canvas.style.position = 'fixed'
    canvas.style.inset = '0'
    canvas.style.width = '100vw'
    canvas.style.height = '100vh'
    canvas.style.pointerEvents = 'none'
    canvas.style.zIndex = '9999'
    document.body.appendChild(canvas)
    canvasRef.current = canvas
    return () => canvas.remove()
  }, [])

  return () => {
    const canvas = canvasRef.current
    if (!canvas) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = window.innerWidth * dpr
    canvas.height = window.innerHeight * dpr
    const ctx = canvas.getContext('2d')
    ctx.scale(dpr, dpr)

    const colors = ['#ff7a00', '#16a34a', '#2563eb', '#d97706', '#dc2626']
    const count = 120
    const particles = Array.from({ length: count }, () => ({
      x: window.innerWidth / 2,
      y: window.innerHeight / 3,
      vx: (Math.random() - 0.5) * 14,
      vy: Math.random() * -12 - 4,
      size: Math.random() * 6 + 4,
      color: colors[Math.floor(Math.random() * colors.length)],
      rotation: Math.random() * 360,
      rotSpeed: (Math.random() - 0.5) * 12,
      life: 1,
    }))

    let raf
    const gravity = 0.35
    const tick = () => {
      ctx.clearRect(0, 0, window.innerWidth, window.innerHeight)
      let alive = false
      for (const p of particles) {
        if (p.life <= 0) continue
        alive = true
        p.vy += gravity
        p.x += p.vx
        p.y += p.vy
        p.rotation += p.rotSpeed
        p.life -= 0.012

        ctx.save()
        ctx.translate(p.x, p.y)
        ctx.rotate((p.rotation * Math.PI) / 180)
        ctx.globalAlpha = Math.max(p.life, 0)
        ctx.fillStyle = p.color
        ctx.fillRect(-p.size / 2, -p.size / 2, p.size, p.size * 0.6)
        ctx.restore()
      }
      if (alive) {
        raf = requestAnimationFrame(tick)
      } else {
        ctx.clearRect(0, 0, window.innerWidth, window.innerHeight)
      }
    }
    raf = requestAnimationFrame(tick)
    setTimeout(() => cancelAnimationFrame(raf), 3000)
  }
}
