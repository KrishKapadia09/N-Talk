import { Suspense, useEffect, useMemo, useRef } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { Sparkles } from '@react-three/drei'
import * as THREE from 'three'

/**
 * HeroOrb — modern interactive 3D Network System.
 * Represents a single unified, fully-connected network graph.
 * 
 * Theme Integration within the Single System:
 * - Central Core (AI Chatbot): Dense neural node cluster at the center.
 * - Orbiting Ring (IoT 4.0): Outer circle loop of sensor nodes connected to the core.
 * - Background Sheet (RAG Database): A structured data grid at the back, connected directly to the core.
 * 
 * Visual Elements:
 * - Exclusively abstract nodes (spheres) and connection lines.
 * - Glowing data packets traveling along connection paths.
 * - Mouse parallax tilt and depth translate.
 */

function NetworkSystemScene({ accentColor, mouse }) {
  const sceneRef = useRef()
  const targetRotation = useRef({ x: 0, y: 0 })
  const targetPosition = useRef({ x: 0, y: 0 })

  // 1. Unified Node Positions (Single Integrated System)
  const nodes = useMemo(() => [
    // --- Central AI Core (Chatbot) ---
    { pos: [0.0, 0.0, 0.0], type: 'core-center' },      // 0 (Center Hub)
    { pos: [0.4, 0.35, 0.4], type: 'core-shell' },      // 1
    { pos: [-0.4, 0.35, -0.4], type: 'core-shell' },    // 2
    { pos: [0.4, -0.35, -0.4], type: 'core-shell' },    // 3
    { pos: [-0.4, -0.35, 0.4], type: 'core-shell' },    // 4
    { pos: [0.0, 0.5, -0.2], type: 'core-shell' },      // 5
    { pos: [0.0, -0.5, 0.2], type: 'core-shell' },      // 6

    // --- Outer Orbiting Ring (IoT 4.0 Sensors) ---
    { pos: [1.35, 0.0, 0.1], type: 'iot' },             // 7
    { pos: [0.95, 0.95, -0.2], type: 'iot' },            // 8
    { pos: [0.0, 1.35, 0.0], type: 'iot' },             // 9
    { pos: [-0.95, 0.95, 0.2], type: 'iot' },           // 10
    { pos: [-1.35, 0.0, -0.1], type: 'iot' },            // 11
    { pos: [-0.95, -0.95, 0.0], type: 'iot' },          // 12
    { pos: [0.0, -1.35, 0.2], type: 'iot' },            // 13
    { pos: [0.95, -0.95, -0.2], type: 'iot' },           // 14

    // --- Background Structured Data Grid (RAG) ---
    { pos: [-1.0, 1.0, -0.85], type: 'rag' },           // 15 (Top-Left)
    { pos: [0.0, 1.0, -0.85], type: 'rag' },            // 16 (Top-Mid)
    { pos: [1.0, 1.0, -0.85], type: 'rag' },            // 17 (Top-Right)
    { pos: [-1.0, 0.0, -0.85], type: 'rag' },           // 18 (Mid-Left)
    { pos: [0.0, 0.0, -0.85], type: 'rag' },            // 19 (Center Grid)
    { pos: [1.0, 0.0, -0.85], type: 'rag' },            // 20 (Mid-Right)
    { pos: [-1.0, -1.0, -0.85], type: 'rag' },          // 21 (Bot-Left)
    { pos: [0.0, -1.0, -0.85], type: 'rag' },           // 22 (Bot-Mid)
    { pos: [1.0, -1.0, -0.85], type: 'rag' },           // 23 (Bot-Right)
  ], [])

  // 2. Unified System Connections (Edges)
  const edges = useMemo(() => [
    // --- AI Core Internal Connections ---
    [0, 1], [0, 2], [0, 3], [0, 4], [0, 5], [0, 6],
    [1, 2], [2, 3], [3, 4], [4, 1], [5, 1], [5, 2], [6, 3], [6, 4],

    // --- IoT Ring Loop Connections ---
    [7, 8], [8, 9], [9, 10], [10, 11], [11, 12], [12, 13], [13, 14], [14, 7],
    // IoT Ring-to-Core Connections (Feeding IoT telemetry into Core)
    [7, 1], [9, 5], [11, 2], [13, 6], [14, 3], [8, 1], [10, 2], [12, 4],

    // --- RAG Database Grid Connections ---
    // Horizontal Lines
    [15, 16], [16, 17],
    [18, 19], [19, 20],
    [21, 22], [22, 23],
    // Vertical Lines
    [15, 18], [18, 21],
    [16, 19], [19, 22],
    [17, 20], [20, 23],
    // RAG-to-Core Connections (Linking retrieved index sheet to Core)
    [19, 0],   // Center grid node to center core
    [16, 5],   // Top mid grid node to top core shell
    [22, 6],   // Bot mid grid node to bot core shell
    [18, 2],   // Mid left grid node to left core shell
    [20, 1],   // Mid right grid node to right core shell
  ], [])

  // 3. Generate line coordinates
  const linePoints = useMemo(() => {
    const points = []
    edges.forEach(([startIdx, endIdx]) => {
      points.push(new THREE.Vector3(...nodes[startIdx].pos))
      points.push(new THREE.Vector3(...nodes[endIdx].pos))
    })
    return points
  }, [nodes, edges])

  const lineGeometry = useMemo(() => {
    return new THREE.BufferGeometry().setFromPoints(linePoints)
  }, [linePoints])

  // 4. Parallax shift and slow rotation passive animation
  useFrame((_, delta) => {
    if (!sceneRef.current) return

    // Slowly rotate passively
    sceneRef.current.rotation.y += delta * 0.015
    sceneRef.current.rotation.x += delta * 0.005

    // Interactive mouse rotation parallax
    targetRotation.current.x = mouse.current.y * 0.22
    targetRotation.current.y = mouse.current.x * 0.26

    // Depth shift parallax translation
    targetPosition.current.x = mouse.current.x * 0.55
    targetPosition.current.y = -mouse.current.y * 0.55

    sceneRef.current.rotation.x = THREE.MathUtils.lerp(sceneRef.current.rotation.x, targetRotation.current.x, 0.04)
    sceneRef.current.rotation.y = THREE.MathUtils.lerp(sceneRef.current.rotation.y, targetRotation.current.y, 0.04)
    sceneRef.current.position.x = THREE.MathUtils.lerp(sceneRef.current.position.x, targetPosition.current.x, 0.04)
    sceneRef.current.position.y = THREE.MathUtils.lerp(sceneRef.current.position.y, targetPosition.current.y, 0.04)
  })

  return (
    <group ref={sceneRef} scale={[1.75, 1.75, 1.75]}>
      <ambientLight intensity={0.4} />
      <pointLight position={[4, 4, 4]} intensity={1.5} color={accentColor} />
      <pointLight position={[-4, -4, -4]} intensity={0.4} color="#ffffff" />

      {/* Network Wires */}
      <lineSegments geometry={lineGeometry}>
        <lineBasicMaterial
          color={accentColor}
          transparent
          opacity={0.16}
          linewidth={1}
        />
      </lineSegments>

      {/* Glass Nodes */}
      {nodes.map((node, i) => (
        <NodePoint key={i} node={node} accentColor={accentColor} />
      ))}

      {/* Flowing Data Packets */}
      {Array.from({ length: 10 }).map((_, i) => (
        <DataPacket key={i} nodes={nodes} edges={edges} accentColor={accentColor} />
      ))}

      {/* Ambient background particles */}
      <Sparkles
        count={50}
        scale={6}
        size={1.1}
        speed={0.07}
        opacity={0.2}
        color={accentColor}
      />
    </group>
  )
}

function NodePoint({ node, accentColor }) {
  const meshRef = useRef()
  const pulsePhase = useMemo(() => {
    const [x, y, z] = node.pos
    return (Math.abs(x * 10 + y * 20 + z * 30) * 1234.56) % (Math.PI * 2)
  }, [node.pos])

  const size = useMemo(() => {
    if (node.type === 'core-center') return 0.09
    if (node.type === 'core-shell') return 0.06
    if (node.type === 'iot') return 0.048
    return 0.042 // rag grid node
  }, [node.type])

  useFrame((state) => {
    const t = state.clock.getElapsedTime()
    if (meshRef.current) {
      // Pulse scale
      const scale = size * (1.0 + Math.sin(t * 2.2 + pulsePhase) * 0.12)
      meshRef.current.scale.set(scale, scale, scale)

      // Emissive glow pulse
      meshRef.current.material.emissiveIntensity = 0.65 + Math.sin(t * 1.5 + pulsePhase) * 0.35
    }
  })

  return (
    <mesh ref={meshRef} position={node.pos}>
      <sphereGeometry args={[1, 16, 16]} />
      <meshStandardMaterial
        color={node.type === 'core-center' ? '#ffffff' : accentColor}
        emissive={accentColor}
        emissiveIntensity={0.7}
        roughness={0.2}
        metalness={0.8}
        transparent
        opacity={0.8}
      />
    </mesh>
  )
}

function DataPacket({ nodes, edges, accentColor }) {
  const groupRef = useRef()

  // Helper to generate a new path (only called inside useFrame loop to remain pure)
  const getNewPath = () => {
    const edge = edges[Math.floor(Math.random() * edges.length)]
    const start = nodes[edge[0]].pos
    const end = nodes[edge[1]].pos
    const reverse = Math.random() > 0.5
    return {
      start: reverse ? end : start,
      end: reverse ? start : end,
      progress: 0,
      speed: 0.25 + Math.random() * 0.3,
    }
  }

  const path = useRef(null)
  if (path.current === null) {
    const initialEdge = edges[0]
    path.current = {
      start: nodes[initialEdge[0]].pos,
      end: nodes[initialEdge[1]].pos,
      progress: 0,
      speed: 0.3,
    }
  }

  useFrame((_, delta) => {
    if (!groupRef.current) return

    path.current.progress += delta * path.current.speed
    if (path.current.progress >= 1.0) {
      path.current = getNewPath()
    }

    const start = path.current.start
    const end = path.current.end
    const progress = path.current.progress

    const x = THREE.MathUtils.lerp(start[0], end[0], progress)
    const y = THREE.MathUtils.lerp(start[1], end[1], progress)
    const z = THREE.MathUtils.lerp(start[2], end[2], progress)

    groupRef.current.position.set(x, y, z)
  })

  return (
    <group ref={groupRef}>
      {/* Glow halo */}
      <mesh>
        <sphereGeometry args={[0.07, 8, 8]} />
        <meshBasicMaterial color={accentColor} transparent opacity={0.35} />
      </mesh>
      {/* Light Core */}
      <mesh>
        <sphereGeometry args={[0.025, 8, 8]} />
        <meshBasicMaterial color="#ffffff" />
      </mesh>
    </group>
  )
}

export default function HeroOrb({ accentColor = '#ff7a00' }) {
  const mouse = useRef({ x: 0, y: 0 })

  useEffect(() => {
    const handlePointerMove = (e) => {
      mouse.current = {
        x: (e.clientX / window.innerWidth) * 2 - 1,
        y: (e.clientY / window.innerHeight) * 2 - 1,
      }
    }
    window.addEventListener('pointermove', handlePointerMove)
    return () => window.removeEventListener('pointermove', handlePointerMove)
  }, [])

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        zIndex: 0,
        pointerEvents: 'none',
        background: '#0a0a0b',
      }}
    >
      <Canvas
        dpr={[1, 2]}
        gl={{ antialias: true, powerPreference: 'high-performance' }}
        camera={{ position: [0, 0, 5.4], fov: 45 }}
      >
        <Suspense fallback={null}>
          <NetworkSystemScene accentColor={accentColor} mouse={mouse} />
        </Suspense>
      </Canvas>
    </div>
  )
}

