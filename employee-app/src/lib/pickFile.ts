import { Platform } from 'react-native';
import * as DocumentPicker from 'expo-document-picker';
import * as FileSystem from 'expo-file-system/legacy';

export type PickedFile = {
  name: string;
  mimetype: string;
  datas: string;
};

const MAX_BYTES = 10 * 1024 * 1024;

/** Pick one supporting document (image/PDF). Returns null if the user cancels. */
export async function pickSupportingDocument(): Promise<PickedFile | null> {
  const result = await DocumentPicker.getDocumentAsync({
    type: ['image/*', 'application/pdf'],
    copyToCacheDirectory: true,
    multiple: false,
    base64: Platform.OS === 'web',
  });
  if (result.canceled || !result.assets?.length) return null;

  const asset = result.assets[0];
  if ((asset.size ?? 0) > MAX_BYTES) {
    throw new Error('attachment_too_large');
  }

  let datas = asset.base64 ?? '';
  if (!datas && asset.uri) {
    if (Platform.OS === 'web' && asset.uri.startsWith('data:')) {
      const comma = asset.uri.indexOf(',');
      datas = comma >= 0 ? asset.uri.slice(comma + 1) : '';
    } else {
      datas = await FileSystem.readAsStringAsync(asset.uri, {
        encoding: FileSystem.EncodingType.Base64,
      });
    }
  }
  if (!datas) {
    throw new Error('invalid_attachment');
  }

  return {
    name: asset.name || 'supporting_document',
    mimetype: asset.mimeType || 'application/octet-stream',
    datas,
  };
}
