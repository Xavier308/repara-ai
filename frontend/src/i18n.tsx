import { createContext, type ReactNode, useContext, useEffect, useState } from 'react';
import { ApiError } from '@/services/api';

const es = {
  tagline: 'Cuando una máquina falla, los pasos para arreglarla.',
  intro:
    'Guarda cada máquina con sus fallas conocidas y sigue la reparación paso a paso. Dentro te esperan máquinas de ejemplo con su manual.',
  tryGuest: 'Probar como invitado',
  guestNote: 'Sin registro. Entras directo.',
  opening: 'Abriendo…',
  login: 'Entrar',
  register: 'Crear cuenta',
  email: 'Email',
  password: 'Contraseña',
  passwordHint: 'Mínimo 8 caracteres',
  noAccount: '¿No tienes cuenta?',
  haveAccount: '¿Ya tienes cuenta?',
  badLogin: 'El email o la contraseña no coinciden.',
  emailTaken: 'Ya hay una cuenta con ese email. Entra con ella.',
  badEmail: 'Revisa el email: no parece válido.',
  forgot: 'Olvidé mi contraseña',
  resetPassword: 'Cambiar contraseña',
  newPassword: 'Contraseña nueva',
  sendCode: 'Enviarme un código',
  checkEmail: 'Revisa tu email',
  codeSent: (email: string) => `Enviamos un código a ${email}. Vence en 15 minutos.`,
  code: 'Código',
  codeHint: 'Si no llega, mira en la carpeta de spam.',
  codeFormat: 'Son 6 números',
  confirmCode: 'Confirmar',
  resend: 'Enviar otro código',
  resendWait: 'Podrás pedirlo en un minuto.',
  changeEmail: 'Usar otro email',
  badCode: 'El código no es correcto o ya venció. Revísalo o pide otro.',
  emailNotSent: 'No se pudo enviar el email. Inténtalo otra vez en un momento.',
  emailTakenGuest: 'Ese email ya tiene una cuenta. Usa otro, o sal y entra con ella.',
  keepAccount: 'Guardar cuenta',
  keepTitle: 'Guarda tu cuenta',
  keepText: 'Estás como invitado. Con un email y una contraseña podrás volver desde cualquier equipo, y conservas tus máquinas.',

  mine: 'Mis máquinas',
  examples: 'Ejemplos',
  logout: 'Salir',
  guestLogoutTitle: '¿Salir de la cuenta de invitado?',
  guestLogoutText: 'No podrás volver a entrar en ella y perderás tus máquinas.',
  examplesIntro: 'Personaliza una para añadirla a tus máquinas y adaptarla a tu taller.',

  search: 'Buscar por nombre, modelo o fabricante',
  addMachine: 'Añadir máquina',
  noResults: (q: string) => `Ninguna máquina coincide con “${q}”.`,
  clearSearch: 'Borrar búsqueda',
  emptyMine: 'Todavía no tienes máquinas',
  emptyMineText: 'Empieza con un ejemplo que ya trae sus fallas y soluciones, o añade la tuya.',
  seeExamples: 'Ver ejemplos',
  emptyExamples: 'Ya personalizaste todos los ejemplos',
  emptyExamplesText: 'Los encuentras en tus máquinas.',
  previous: 'Anterior',
  next: 'Siguiente',
  pageOf: (page: number, total: number) => `Página ${page} de ${total}`,
  issueCount: (n: number) =>
    n === 0 ? 'Sin fallas' : n === 1 ? '1 falla conocida' : `${n} fallas conocidas`,

  model: 'Modelo',
  series: 'Serie',
  manufacturer: 'Fabricante',
  category: 'Categoría',
  department: 'Departamento',
  type: 'Tipo',
  example: 'Ejemplo',
  customize: 'Personalizar',
  customizing: 'Personalizando…',
  customizeHint: 'Se añade a tus máquinas. El ejemplo no cambia.',
  edit: 'Editar',
  delete: 'Borrar',
  cancel: 'Cancelar',
  back: 'Volver',
  deleteMachineTitle: (name: string) => `¿Borrar ${name}?`,
  deleteMachineText: 'Se borran también sus fallas, soluciones y archivos. No se puede deshacer.',

  issues: 'Fallas conocidas',
  addIssue: 'Añadir falla',
  noIssues: 'Esta máquina no tiene fallas registradas',
  noIssuesText: 'Anota la primera con los pasos que la resuelven y la tendrás a mano la próxima vez.',
  findIssue: 'Buscar falla',
  findIssueIntro: 'Cuenta qué le pasa a la máquina, o escribe el código de error.',
  findIssuePlaceholder: 'Por ejemplo: no calienta',
  tryThese: 'Prueba con:',
  searchExamples: ['La primera capa no se pega', 'El café sale frío', 'No enciende', '0300-0200'],
  resultCount: (n: number) => (n === 1 ? '1 falla' : `${n} fallas`),
  noIssueFound: (q: string) => `Ninguna falla coincide con “${q}”. Prueba con otras palabras.`,
  searchEverywhere: 'Buscar en todas las máquinas',
  filterIssues: 'Cuenta qué le pasa, o escribe un código',
  noIssueMatch: 'Ninguna falla de esta máquina coincide.',
  noSolutions: 'Esta falla todavía no tiene soluciones.',
  stepsDone: (done: number, total: number) => `${done} de ${total} pasos hechos`,
  allDone: 'Todos los pasos hechos',
  startOver: 'Empezar de nuevo',
  deleteIssueTitle: '¿Borrar esta falla?',
  deleteIssueText: 'Se borra con sus soluciones y fotos. No se puede deshacer.',
  difficulty: 'Dificultad',
  easy: 'Fácil',
  medium: 'Media',
  hard: 'Difícil',
  time: 'Tiempo',

  manual: 'Manual',
  photos: 'Fotos',
  addPhotos: 'Añadir fotos',
  addManual: 'Añadir manual',
  uploading: (n: number, total: number) =>
    total > 1 ? `Subiendo ${n} de ${total}…` : 'Subiendo…',
  photoOf: (n: number, total: number) => `Foto ${n} de ${total}`,
  openPhoto: (n: number, total: number) => `Ver foto ${n} de ${total} en grande`,
  previousPhoto: 'Foto anterior',
  nextPhoto: 'Foto siguiente',
  close: 'Cerrar',
  photoLimits: 'JPG, PNG o WebP. La primera que subas sale en la placa.',
  manualLimits: 'PDF de hasta 20 MB.',
  badFileType: 'Ese tipo de archivo no se admite.',
  fileTooBig: 'El archivo pesa demasiado.',
  noStorage: 'Aquí no se pueden subir archivos: falta configurar el almacenamiento.',
  uploadFailed: 'No se pudo subir el archivo. Inténtalo otra vez.',
  quota: 'El archivo pesa demasiado o ya no te queda espacio.',
  deleteFileTitle: '¿Borrar este archivo?',

  newMachine: 'Nueva máquina',
  editMachine: 'Editar máquina',
  name: 'Nombre',
  description: 'Descripción',
  optional: 'opcional',
  save: 'Guardar cambios',
  saving: 'Guardando…',

  newIssue: 'Nueva falla',
  editIssue: 'Editar falla',
  issueTitle: '¿Qué falla?',
  issueTitleHint: 'Por ejemplo: el motor se apaga a los pocos segundos',
  keywords: 'Palabras clave',
  keywordsHint: 'Separadas por comas: códigos de error, piezas, síntomas',
  solutions: 'Soluciones',
  solutionN: (n: number) => `Solución ${n}`,
  solutionTitle: 'Qué hacer',
  estTime: 'Tiempo estimado',
  estTimeHint: 'Por ejemplo: 20 min',
  steps: 'Pasos',
  stepN: (n: number) => `Paso ${n}`,
  addStep: 'Añadir paso',
  addSolution: 'Añadir solución',
  removeSolution: 'Quitar solución',
  removeStep: 'Quitar paso',
  moveUp: 'Subir paso',
  moveDown: 'Bajar paso',
  discardTitle: '¿Descartar los cambios?',
  discardText: 'Lo que escribiste no se ha guardado.',
  discard: 'Descartar',
  keepEditing: 'Seguir editando',
  inheritedNote: 'Viene del ejemplo. Al guardar, el cambio queda solo en tu máquina.',

  loading: 'Cargando…',
  waking: 'La app estaba en reposo. Tarda unos segundos en despertar…',
  retry: 'Reintentar',
  notFound: 'Esta página no existe o no tienes acceso a ella.',
  offline: 'No hay conexión con el servidor. Revisa tu internet e inténtalo otra vez.',
  tooMany: 'Demasiados intentos seguidos. Espera unos minutos.',
  changed: 'Esto cambió mientras lo editabas. Recarga la página para ver la última versión.',
  invalid: 'Hay algún dato que no es válido. Revísalo e inténtalo otra vez.',
  serverError: 'El servidor tuvo un problema. Inténtalo otra vez en un momento.',
};

export type Texts = typeof es;

const en: Texts = {
  tagline: 'When a machine fails, the steps to fix it.',
  intro:
    'Keep every machine with its known issues and follow the repair step by step. Example machines with their manuals are waiting inside.',
  tryGuest: 'Try it as a guest',
  guestNote: 'No sign-up. You go straight in.',
  opening: 'Opening…',
  login: 'Log in',
  register: 'Create account',
  email: 'Email',
  password: 'Password',
  passwordHint: 'At least 8 characters',
  noAccount: 'No account yet?',
  haveAccount: 'Already have an account?',
  badLogin: 'That email and password don’t match.',
  emailTaken: 'There is already an account with that email. Log in instead.',
  badEmail: 'Check the email: it doesn’t look valid.',
  forgot: 'I forgot my password',
  resetPassword: 'Change password',
  newPassword: 'New password',
  sendCode: 'Email me a code',
  checkEmail: 'Check your email',
  codeSent: (email) => `We sent a code to ${email}. It expires in 15 minutes.`,
  code: 'Code',
  codeHint: 'If it doesn’t arrive, look in your spam folder.',
  codeFormat: 'It’s 6 digits',
  confirmCode: 'Confirm',
  resend: 'Send another code',
  resendWait: 'You can ask for one in a minute.',
  changeEmail: 'Use another email',
  badCode: 'That code isn’t right or has expired. Check it or ask for another.',
  emailNotSent: 'The email couldn’t be sent. Try again in a moment.',
  emailTakenGuest: 'That email already has an account. Use another, or log out and log in with it.',
  keepAccount: 'Save account',
  keepTitle: 'Save your account',
  keepText: 'You’re here as a guest. With an email and a password you can come back from any device, and you keep your machines.',

  mine: 'My machines',
  examples: 'Examples',
  logout: 'Log out',
  guestLogoutTitle: 'Leave the guest account?',
  guestLogoutText: 'You won’t be able to get back in, and you’ll lose your machines.',
  examplesIntro: 'Customize one to add it to your machines and adapt it to your shop.',

  search: 'Search by name, model or manufacturer',
  addMachine: 'Add machine',
  noResults: (q) => `No machine matches “${q}”.`,
  clearSearch: 'Clear search',
  emptyMine: 'You don’t have any machines yet',
  emptyMineText: 'Start from an example that already has its issues and fixes, or add your own.',
  seeExamples: 'See examples',
  emptyExamples: 'You have customized every example',
  emptyExamplesText: 'You’ll find them in your machines.',
  previous: 'Previous',
  next: 'Next',
  pageOf: (page, total) => `Page ${page} of ${total}`,
  issueCount: (n) => (n === 0 ? 'No issues' : n === 1 ? '1 known issue' : `${n} known issues`),

  model: 'Model',
  series: 'Series',
  manufacturer: 'Manufacturer',
  category: 'Category',
  department: 'Department',
  type: 'Type',
  example: 'Example',
  customize: 'Customize',
  customizing: 'Customizing…',
  customizeHint: 'It’s added to your machines. The example doesn’t change.',
  edit: 'Edit',
  delete: 'Delete',
  cancel: 'Cancel',
  back: 'Back',
  deleteMachineTitle: (name) => `Delete ${name}?`,
  deleteMachineText: 'Its issues, solutions and files are deleted too. This can’t be undone.',

  issues: 'Known issues',
  addIssue: 'Add issue',
  noIssues: 'This machine has no recorded issues',
  noIssuesText: 'Write down the first one with the steps that fix it, and it’ll be here next time.',
  findIssue: 'Find an issue',
  findIssueIntro: 'Say what’s wrong with the machine, or type the error code.',
  findIssuePlaceholder: 'For example: it doesn’t heat up',
  tryThese: 'Try:',
  searchExamples: ['First layer won’t stick', 'Coffee comes out cold', 'It doesn’t turn on', '0300-0200'],
  resultCount: (n) => (n === 1 ? '1 issue' : `${n} issues`),
  noIssueFound: (q) => `No issue matches “${q}”. Try other words.`,
  searchEverywhere: 'Search every machine',
  filterIssues: 'Say what’s wrong, or type a code',
  noIssueMatch: 'No issue on this machine matches.',
  noSolutions: 'This issue has no solutions yet.',
  stepsDone: (done, total) => `${done} of ${total} steps done`,
  allDone: 'All steps done',
  startOver: 'Start over',
  deleteIssueTitle: 'Delete this issue?',
  deleteIssueText: 'Its solutions and photos are deleted too. This can’t be undone.',
  difficulty: 'Difficulty',
  easy: 'Easy',
  medium: 'Medium',
  hard: 'Hard',
  time: 'Time',

  manual: 'Manual',
  photos: 'Photos',
  addPhotos: 'Add photos',
  addManual: 'Add manual',
  uploading: (n, total) => (total > 1 ? `Uploading ${n} of ${total}…` : 'Uploading…'),
  photoOf: (n, total) => `Photo ${n} of ${total}`,
  openPhoto: (n, total) => `View photo ${n} of ${total} full size`,
  previousPhoto: 'Previous photo',
  nextPhoto: 'Next photo',
  close: 'Close',
  photoLimits: 'JPG, PNG or WebP. The first one you add goes on the plate.',
  manualLimits: 'PDF up to 20 MB.',
  badFileType: 'That file type isn’t supported.',
  fileTooBig: 'The file is too big.',
  noStorage: 'Files can’t be uploaded here: storage isn’t set up.',
  uploadFailed: 'The file couldn’t be uploaded. Try again.',
  quota: 'The file is too big or you’re out of space.',
  deleteFileTitle: 'Delete this file?',

  newMachine: 'New machine',
  editMachine: 'Edit machine',
  name: 'Name',
  description: 'Description',
  optional: 'optional',
  save: 'Save changes',
  saving: 'Saving…',

  newIssue: 'New issue',
  editIssue: 'Edit issue',
  issueTitle: 'What’s failing?',
  issueTitleHint: 'For example: the motor shuts off after a few seconds',
  keywords: 'Keywords',
  keywordsHint: 'Separated by commas: error codes, parts, symptoms',
  solutions: 'Solutions',
  solutionN: (n) => `Solution ${n}`,
  solutionTitle: 'What to do',
  estTime: 'Estimated time',
  estTimeHint: 'For example: 20 min',
  steps: 'Steps',
  stepN: (n) => `Step ${n}`,
  addStep: 'Add step',
  addSolution: 'Add solution',
  removeSolution: 'Remove solution',
  removeStep: 'Remove step',
  moveUp: 'Move step up',
  moveDown: 'Move step down',
  discardTitle: 'Discard your changes?',
  discardText: 'What you wrote hasn’t been saved.',
  discard: 'Discard',
  keepEditing: 'Keep editing',
  inheritedNote: 'This comes from the example. When you save, only your machine changes.',

  loading: 'Loading…',
  waking: 'The app was asleep. It takes a few seconds to wake up…',
  retry: 'Try again',
  notFound: 'This page doesn’t exist or you don’t have access to it.',
  offline: 'Can’t reach the server. Check your connection and try again.',
  tooMany: 'Too many attempts in a row. Wait a few minutes.',
  changed: 'This changed while you were editing. Reload the page to see the latest version.',
  invalid: 'Something you entered isn’t valid. Check it and try again.',
  serverError: 'The server had a problem. Try again in a moment.',
};

const LANGUAGES = { es, en };
type Language = keyof typeof LANGUAGES;
const KEY = 'repara.lang';

function initialLanguage(): Language {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === 'es' || saved === 'en') return saved;
  } catch {
    // Sin almacenamiento se usa el idioma del navegador.
  }
  return navigator.language.toLowerCase().startsWith('es') ? 'es' : 'en';
}

const Context = createContext({ t: es, language: 'es' as Language, toggle: () => {} });

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState(initialLanguage);
  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);
  const toggle = () => {
    const next = language === 'es' ? 'en' : 'es';
    setLanguage(next);
    try {
      localStorage.setItem(KEY, next);
    } catch {
      // Solo se recuerda si se puede.
    }
  };
  return <Context value={{ t: LANGUAGES[language], language, toggle }}>{children}</Context>;
}

export const useLanguage = () => useContext(Context);
export const useTexts = () => useContext(Context).t;

export function errorText(t: Texts, error: unknown): string {
  const status = error instanceof ApiError ? error.status : -1;
  if (status === 0) return t.offline;
  if (status === 403 || status === 404) return t.notFound;
  if (status === 409) return t.changed;
  if (status === 422) return t.invalid;
  if (status === 429) return t.tooMany;
  return t.serverError;
}
