/** Cambios sin guardar. Quien vaya a sacar a la persona de la pantalla pregunta antes con `mayLeave`. */
export const unsaved = { current: false };

export const mayLeave = () => {
  if (unsaved.current && !window.confirm("Tienes cambios sin guardar. ¿Quieres perderlos?")) return false;
  unsaved.current = false;
  return true;
};
