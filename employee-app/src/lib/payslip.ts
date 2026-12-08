import { Platform } from 'react-native';
import { Directory, File, Paths } from 'expo-file-system';
import * as Sharing from 'expo-sharing';
import { apiBlob, authHeader, endpointUrl } from '@/api/client';

/** Downloads a payslip PDF. Web: browser download. Native: save to cache, then open the share sheet (save / print / open in). */
export async function downloadPayslip(id: number, fileName: string): Promise<void> {
  const safeName = `${fileName.replace(/[^A-Za-z0-9._-]+/g, '_')}.pdf`;

  if (Platform.OS === 'web') {
    const blob = await apiBlob('payslips/download', { id });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = safeName;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30_000);
    return;
  }

  const folder = new Directory(Paths.cache, 'payslips');
  folder.create({ idempotent: true, intermediates: true });
  const target = new File(folder, safeName);
  if (target.exists) target.delete();
  const task = File.createDownloadTask(endpointUrl('payslips/download', { id }), target, { headers: authHeader() });
  const saved = await task.downloadAsync();
  if (!saved) throw new Error('download_cancelled');
  if (await Sharing.isAvailableAsync()) {
    await Sharing.shareAsync(saved.uri, { mimeType: 'application/pdf', UTI: 'com.adobe.pdf', dialogTitle: safeName });
  }
}
