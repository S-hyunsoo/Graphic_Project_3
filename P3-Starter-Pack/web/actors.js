// Movement and animation for the player character.
import * as THREE from 'three';
import { pushOut } from './physics.js';

export function turnToward(heading, target, rate, dt) {
  let d = (target - heading + Math.PI) % (2 * Math.PI);
  if (d < 0) d += 2 * Math.PI;
  d -= Math.PI;
  const step = rate * dt;
  return Math.abs(d) <= step ? target : heading + Math.sign(d) * step;
}

// heading whose forward (+Z of the model) points along v on the ground
export const headingOf = (v) => Math.atan2(v.x, v.z);

// Wraps an AnimationMixer so that play(name) cross-fades like python/gltf.py Animator.
export class Animator {
  constructor(root, clips) {
    this.mixer = new THREE.AnimationMixer(root);
    this.actions = {};
    for (const c of clips) this.actions[c.name] = this.mixer.clipAction(c);
    this.current = null;
  }
  has(name) { return name in this.actions; }
  play(name, { fade = 0.2, loop = true, restart = false } = {}) {
    const next = this.actions[name];
    if (!next || (next === this.current && !restart)) return;
    next.reset();
    next.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
    next.clampWhenFinished = !loop;
    next.play();
    if (this.current && this.current !== next) this.current.crossFadeTo(next, fade, false);
    this.current = next;
  }
  duration(name) { return this.actions[name].getClip().duration; }
  update(dt) { this.mixer.update(dt); }
}

export class Player {
  static WALK = 2.2; static SPRINT = 5.0; static TURN = 10.0;
  static RADIUS = 0.35;                 // m, for collision
  static THROW_SPEED = [5.5, 3.5];      // m/s forward, up

  constructor(obj, anim, colliders = []) {
    this.obj = obj;
    this.anim = anim;
    this.colliders = colliders;
    this.anim.play('idle');
    this.emote = 0;          // seconds left in a one-shot emote
    this.onThrow = [];       // observers: f(player)
    this.onStep = [];        // observers: f(player), once per footstep
    this.stride = 0;
  }
  get pos() { return this.obj.position; }

  oneShot(clip, repeat = 1) {
    if (!this.anim.has(clip)) return;
    this.anim.play(clip, { fade: 0.1, loop: false, restart: true });
    this.emote = this.anim.duration(clip) * repeat;
  }
  wave() {
    this.oneShot('emote-yes', 2);
  }
  // turn to `direction` (ground vector) and throw the ball
  throw(ball, direction) {
    const d = direction.clone().setY(0).normalize();
    this.obj.rotation.y = headingOf(d);
    this.oneShot('interact-right', 2);
    const start = this.pos.clone().addScaledVector(d, 0.4).add(new THREE.Vector3(0, 1.1, 0));
    ball.throw(start, d.clone().multiplyScalar(Player.THROW_SPEED[0]).setY(Player.THROW_SPEED[1]));
    for (const f of this.onThrow) f(this);
  }

  update(dt, move, sprint) {
    let speed = 0;
    if (move.lengthSq() > 1e-12) {
      speed = sprint ? Player.SPRINT : Player.WALK;
      const bx = this.obj.position.x, bz = this.obj.position.z;
      this.obj.position.addScaledVector(move, speed * dt);
      pushOut(this.obj.position, Player.RADIUS, this.colliders);
      this.stride += Math.hypot(this.obj.position.x - bx, this.obj.position.z - bz);
      if (this.stride > (sprint ? 1.25 : 0.75)) {          // metres between footsteps
        this.stride = 0;
        for (const f of this.onStep) f(this);
      }
      this.obj.rotation.y = turnToward(this.obj.rotation.y, headingOf(move), Player.TURN, dt);
    }
    if (this.emote > 0) {
      this.emote -= dt;
      if (speed > 0) this.emote = 0;
    }
    if (this.emote <= 0) this.anim.play(speed === 0 ? 'idle' : sprint ? 'sprint' : 'walk');
    this.anim.update(dt);
  }
}
