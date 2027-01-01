import { useQuery } from '@tanstack/react-query';
import { useTexts } from '@/i18n';
import { api, type FileInfo } from '@/services/api';

/** Dirección para pedir que se quite una foto. Sin ella no se enseña el enlace. */
export function useReportEmail() {
  const options = useQuery({
    queryKey: ['auth-options'],
    queryFn: api.authOptions,
    staleTime: Number.POSITIVE_INFINITY,
  });
  return options.data?.report_email ?? null;
}

/** De quién es una foto de internet, y cómo pedir que se quite. */
export default function PhotoCredit({ photo }: { photo: FileInfo }) {
  const t = useTexts();
  const email = useReportEmail();
  const { source } = photo;
  if (!source) return null;
  const mail = new URLSearchParams({
    subject: t.reportSubject(photo.id),
    body: t.reportBody(source.page),
  });
  return (
    <p className="photo-credit">
      {t.photoBy}{' '}
      <a href={source.page} target="_blank" rel="noopener noreferrer">
        {source.credit}
      </a>
      {source.license && (
        <>
          {' ('}
          {source.license_url ? (
            <a href={source.license_url} target="_blank" rel="noopener noreferrer">
              {source.license}
            </a>
          ) : (
            source.license
          )}
          )
        </>
      )}
      {email && (
        <>
          {'. '}
          <a href={`mailto:${email}?${String(mail).replace(/\+/g, '%20')}`}>{t.reportPhoto}</a>
        </>
      )}
    </p>
  );
}
