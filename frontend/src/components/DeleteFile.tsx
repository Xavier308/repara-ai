import { useMutation, useQueryClient } from '@tanstack/react-query';
import Dialog from '@/components/Dialog';
import { useTexts } from '@/i18n';
import { api } from '@/services/api';

export default function DeleteFile({ id, onClose }: { id: number; onClose: () => void }) {
  const t = useTexts();
  const client = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api.deleteFile(id),
    onSuccess: async () => {
      await client.invalidateQueries();
      onClose();
    },
  });
  return (
    <Dialog
      title={t.deleteFileTitle}
      confirm={t.delete}
      busy={remove.isPending}
      error={remove.error}
      onConfirm={() => remove.mutate()}
      onCancel={onClose}
    />
  );
}
