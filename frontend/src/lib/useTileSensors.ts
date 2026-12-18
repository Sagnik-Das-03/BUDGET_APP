import { MouseSensor, TouchSensor, useSensor, useSensors } from '@dnd-kit/core';

// Mouse: drag after 5px, so a click still works. Touch: press and hold first -
// the tiles cover most of a phone's screen, and starting on movement alone
// turned every attempt to scroll past them into a drag.
export function useTileSensors() {
  return useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 5 } }),
  );
}
