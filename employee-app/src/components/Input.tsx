import React, { useState } from 'react';
import { Pressable, StyleSheet, TextInput, TextInputProps, View } from 'react-native';
import { Eye, EyeOff } from 'lucide-react-native';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius, space } from '@/theme/tokens';
import { fontFamily, Text } from './Text';

type Props = Omit<TextInputProps, 'style'> & {
  label: string;
  error?: string | null;
  helper?: string;
  secure?: boolean;
  /** Force left-to-right text (emails, usernames, codes) even in Arabic. */
  ltr?: boolean;
  multiline?: boolean;
};

export type TextInputRef = React.ComponentRef<typeof TextInput>;

export const Input = React.forwardRef<TextInputRef, Props>(function Input(
  { label, error, helper, secure, ltr, multiline, onFocus, onBlur, ...rest },
  ref,
) {
  const { colors } = useTheme();
  const { lang, row, align, t } = useLang();
  const [focused, setFocused] = useState(false);
  const [hidden, setHidden] = useState(!!secure);
  const borderColor = error ? colors.danger : focused ? colors.primary : colors.border;

  return (
    <View style={styles.wrap}>
      <Text variant="label" color="secondary">
        {label}
      </Text>
      <View
        style={[
          row,
          styles.field,
          {
            backgroundColor: colors.surface,
            borderColor,
            borderWidth: focused || error ? 2 : 1,
            minHeight: multiline ? 112 : minTouch + 4,
            alignItems: multiline ? 'flex-start' : 'center',
          },
        ]}
      >
        <TextInput
          ref={ref}
          accessibilityLabel={label}
          placeholderTextColor={colors.textSecondary}
          secureTextEntry={hidden}
          multiline={multiline}
          textAlignVertical={multiline ? 'top' : 'center'}
          onFocus={(e) => {
            setFocused(true);
            onFocus?.(e);
          }}
          onBlur={(e) => {
            setFocused(false);
            onBlur?.(e);
          }}
          {...rest}
          style={[
            styles.input,
            {
              color: colors.text,
              fontFamily: fontFamily(lang, '400'),
              textAlign: ltr ? 'left' : align.textAlign,
              writingDirection: ltr ? 'ltr' : align.writingDirection,
              paddingTop: multiline ? space.md : 0,
            },
            // react-native-web: remove the browser focus outline, the border already shows focus.
            { outlineStyle: 'none' } as object,
          ]}
        />
        {secure ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={hidden ? t('showPassword') : t('hidePassword')}
            hitSlop={8}
            onPress={() => setHidden((v) => !v)}
            style={styles.toggle}
          >
            {hidden ? <Eye size={20} color={colors.textSecondary} /> : <EyeOff size={20} color={colors.textSecondary} />}
          </Pressable>
        ) : null}
      </View>
      {error ? (
        <Text variant="caption" color="danger" accessibilityLiveRegion="polite" role="alert">
          {error}
        </Text>
      ) : helper ? (
        <Text variant="caption" color="secondary">
          {helper}
        </Text>
      ) : null}
    </View>
  );
});

const styles = StyleSheet.create({
  wrap: { gap: space.xs + 2 },
  field: { borderRadius: radius.md, paddingHorizontal: space.lg, gap: space.sm },
  input: { flex: 1, fontSize: 16, paddingVertical: space.md },
  toggle: { width: 36, height: 36, alignItems: 'center', justifyContent: 'center' },
});
