import React, { useState } from 'react';
import { Pressable, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { Paperclip, X } from 'lucide-react-native';
import { Api } from '@/api/endpoints';
import { Button } from '@/components/Button';
import { Input } from '@/components/Input';
import { Screen } from '@/components/Screen';
import { Text } from '@/components/Text';
import { useToast } from '@/components/Toast';
import { keys } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { errorMessage } from '@/lib/errors';
import { pickSupportingDocument, type PickedFile } from '@/lib/pickFile';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius, space } from '@/theme/tokens';

export default function NewHrMessage() {
  const { t, row } = useLang();
  const { colors } = useTheme();
  const router = useRouter();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [body, setBody] = useState('');
  const [attachment, setAttachment] = useState<PickedFile | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const locked = busy || submitted;

  const leaveScreen = () => {
    if (router.canGoBack()) {
      router.back();
      return;
    }
    router.replace('/hr-messages');
  };

  const pickAttachment = async () => {
    if (locked) return;
    try {
      const file = await pickSupportingDocument();
      if (!file) return;
      setAttachment(file);
    } catch (error) {
      const code = error instanceof Error ? error.message : '';
      toast.show(code === 'attachment_too_large' ? t('documentTooLarge') : t('documentPickFailed'), 'error');
    }
  };

  const submit = async () => {
    if (locked) return;
    const next: Record<string, string> = {};
    if (!body.trim()) next.body = t('hrMessageBodyRequired');
    setErrors(next);
    if (Object.keys(next).length) return;

    setBusy(true);
    try {
      await Api.hrMessageCreate({
        body: body.trim(),
        ...(attachment
          ? {
              attachment: {
                name: attachment.name,
                mimetype: attachment.mimetype,
                datas: attachment.datas,
              },
            }
          : {}),
      });
      setSubmitted(true);
      toast.show(t('hrMessageSent'));
      queryClient.invalidateQueries({ queryKey: keys.hrMessages });
      router.replace('/hr-messages');
    } catch (error) {
      toast.show(errorMessage(error, t), 'error');
      setBusy(false);
    }
  };

  return (
    <Screen title={t('newHrMessageTitle')} back={!submitted} onBack={leaveScreen}>
      <View style={{ gap: space.lg }}>
        <Text color="secondary">{t('hrMessageBodyHint')}</Text>

        <Input
          label={t('hrMessageBody')}
          value={body}
          onChangeText={(value) => {
            setBody(value);
            setErrors((e) => ({ ...e, body: '' }));
          }}
          multiline
          placeholder={t('hrMessageBodyHint')}
          error={errors.body}
          editable={!locked}
        />

        <View style={{ gap: space.sm, opacity: locked ? 0.6 : 1 }}>
          <Text variant="label" color="secondary">
            {t('hrMessageAttachment')}
          </Text>
          <Text variant="caption" color="secondary">
            {t('hrMessageAttachmentHint')}
          </Text>
          {attachment ? (
            <View
              style={[
                row,
                {
                  alignItems: 'center',
                  gap: space.sm,
                  backgroundColor: colors.surface,
                  borderColor: colors.border,
                  borderWidth: 1,
                  borderRadius: radius.md,
                  minHeight: minTouch,
                  paddingHorizontal: space.lg,
                },
              ]}
            >
              <Paperclip size={18} color={colors.primary} />
              <Text style={{ flex: 1 }} numberOfLines={1}>
                {attachment.name}
              </Text>
              {!locked ? (
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel={t('changeDocument')}
                  onPress={() => setAttachment(null)}
                  hitSlop={8}
                  style={{ padding: 4 }}
                >
                  <X size={18} color={colors.textSecondary} />
                </Pressable>
              ) : null}
            </View>
          ) : null}
          {!locked ? (
            <Button
              label={attachment ? t('changeDocument') : t('attachDocument')}
              variant="secondary"
              icon={Paperclip}
              onPress={pickAttachment}
              disabled={busy}
            />
          ) : null}
        </View>

        {!submitted ? (
          <>
            <Button
              label={busy ? t('submitting') : t('submitRequest')}
              onPress={submit}
              loading={busy}
              disabled={busy}
            />
            <Button label={t('cancel')} variant="secondary" onPress={leaveScreen} disabled={busy} />
          </>
        ) : null}
      </View>
    </Screen>
  );
}
