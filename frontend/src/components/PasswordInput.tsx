import { Eye, EyeOff } from 'lucide-react';
import { type ComponentProps, useState } from 'react';
import { useTexts } from '@/i18n';

/** Contraseña con un botón para ver lo que se escribió. Empieza siempre oculta. */
export default function PasswordInput(props: Omit<ComponentProps<'input'>, 'type'>) {
  const t = useTexts();
  const [visible, setVisible] = useState(false);
  return (
    <div className="password">
      <input
        {...props}
        type={visible ? 'text' : 'password'}
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
      />
      <button
        type="button"
        className="icon"
        aria-label={visible ? t.hidePassword : t.showPassword}
        title={visible ? t.hidePassword : t.showPassword}
        // Sin esto, tocarlo cierra el teclado del teléfono.
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => setVisible(!visible)}
      >
        {visible ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
      </button>
    </div>
  );
}
