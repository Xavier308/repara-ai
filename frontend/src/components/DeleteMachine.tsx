import { useMutation, useQueryClient } from '@tanstack/react-query';
import Dialog from '@/components/Dialog';
import { useTexts } from '@/i18n';
import { api, type MachineInfo } from '@/services/api';

export default function DeleteMachine({
  machine,
  onDone,
  onClose,
}: {
  machine: MachineInfo;
  onDone?: () => void;
  onClose: () => void;
}) {
  const t = useTexts();
  const client = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api.deleteMachine(machine.id),
    onSuccess: () => {
      onClose();
      onDone?.();
      client.removeQueries({ queryKey: ['machine', machine.id] });
      return client.invalidateQueries();
    },
  });
  return (
    <Dialog
      title={t.deleteMachineTitle(machine.name)}
      confirm={t.delete}
      busy={remove.isPending}
      error={remove.error}
      onConfirm={() => remove.mutate()}
      onCancel={onClose}
    >
      {machine.org_id ? `${t.deleteForTeam} ` : ''}
      {machine.forked_from_id ? t.deleteCopyText : t.deleteMachineText}
    </Dialog>
  );
}
