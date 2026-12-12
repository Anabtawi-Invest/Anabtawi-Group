export type CheckInGreetingCategory = 'early' | 'ontime' | 'late';
export type GreetingCategory = CheckInGreetingCategory | 'checkout';
export type GreetingLang = 'en' | 'ar';

export type AttendanceGreeting = {
  category: GreetingCategory;
  message: string;
  date: string;
};

const MESSAGES: Record<GreetingLang, Record<CheckInGreetingCategory, string[]>> = {
  ar: {
    early: [
      'ما شاء الله! سبّاق اليوم، صباح النشاط! 🌟',
      'مين قدّك؟ وصلت قبل الجميع!',
      'صباح الهمة يا بطل!',
      'واضح إنك ناوي تبدع اليوم!',
      'وصلت بدري، شكلك متصالح مع المنبّه! 😄',
      'بداية قوية ليوم مليء بالإنجازات!',
      'هيك بنحب الالتزام، يعطيك العافية!',
      'الشمس لسه بتصحى وإنت وصلت! ☀️',
      'يومك بدأ صح، استمر!',
      'صباح الإنجاز لأكثر الموظفين نشاطاً!',
    ],
    ontime: [
      'صباح الخير يا موظفنا النشيط! ❤️',
      'صباح الورد، نورت المكتب!',
      'وصلت بالوقت المناسب، بداية موفقة!',
      'صباح النشاط والإنجاز!',
      'هيك بنحب البداية المرتبة!',
      'أهلاً بصانع الإنجازات، يومك سعيد!',
      'صباح الخير، وجودك اليوم إضافة جميلة للفريق.',
      'القهوة جاهزة؟ يلا نبدأ يومنا! ☕',
      'يوم جديد، فرص جديدة، وإنجازات أكبر!',
      'نورت، نتمنى لك يوماً مليئاً بالنجاح!',
      'صباح الهمة، الله يعطيك العافية!',
      'حضورك بالوقت المناسب أول إنجازات اليوم!',
    ],
    late: [
      'متأخر اليوم يا باشا؟ 😄',
      'صباح الخير، شكلك احتجت خمس دقايق زيادة!',
      'وين هالغيبة؟ المكتب كان ناطرك!',
      'المنبّه زعل منك اليوم؟ 😂',
      'القهوة لحقت تبرد وإنت بالطريق! ☕',
      'صباح النور، نورت ولو متأخر شوي!',
      'شكله الطريق كان عنده رأي ثاني اليوم!',
      'تأخرنا شوي اليوم، بس لسه في مجال للإبداع!',
      'يا أهلاً، أخيراً وصل نجم اليوم!',
      'المنبّه رنّ، بس واضح إنكم ما اتفقتوا! 😅',
      'صباح الخير، بكرا بدنا نشوفك من السبّاقين!',
      'المهم وصلت بالسلامة، يومك سعيد!',
      'شكلك عملت Snooze أكثر من مرة اليوم!',
      'يا باشا، الدوام بلّش وإحنا مستنيينك! 😄',
    ],
  },
  en: {
    early: [
      'Good morning, early bird! ☀️',
      'Someone is off to a great start today!',
      "You're ahead of the clock. Well done!",
      'Early arrival, great attitude!',
      "The day hasn't even started, and you're already here!",
      "That's what we call a great start!",
      'Ready to make today amazing?',
      'Keep up the great energy!',
      'The early bird catches the opportunities!',
      'Starting the day like a champion!',
    ],
    ontime: [
      'Good morning, our star employee!',
      'Right on time! Have a wonderful day!',
      'Good morning! Great to have you here!',
      'Another day, another opportunity to shine!',
      "Welcome! Let's make today productive!",
      'Perfect timing! Have a fantastic day!',
      'Your positive energy is always welcome!',
      "Coffee ready? Let's get things done! ☕",
      'Wishing you a day full of success!',
      'Great start! Keep shining!',
    ],
    late: [
      'Running a little late today, boss? 😄',
      'Good morning! Someone needed a few extra minutes!',
      'We were waiting for you!',
      'Did your alarm clock give up on you today? 😂',
      'The coffee almost got cold waiting for you!',
      'Better late than never! Welcome!',
      'Looks like the road had other plans today!',
      'A little late, but ready to make a difference!',
      'Finally! Our star has arrived!',
      'Snooze button won again?',
      'We hope tomorrow starts a little earlier!',
      'Welcome aboard! Have a great day!',
    ],
  },
};

const CHECKOUT_MESSAGES: Record<GreetingLang, string[]> = {
  ar: [
    'شكراً على يومك، رافقتك السلامة.',
    'شكراً على جهودك اليوم، رافقتك السلامة.',
    'يعطيك العافية، وتوصل بالسلامة.',
    'شكراً على حضورك اليوم، رافقتك السلامة.',
    'يومك كان طيباً، رافقتك السلامة في طريقك.',
    'شكراً على يومك، ارتاح ورافقتك السلامة.',
  ],
  en: [
    'Thank you for today. Safe travels.',
    'Thank you for your effort today. Have a safe trip home.',
    'Well done today. Go safely.',
    'Thank you for being here today. Take care on the way.',
    'A good day of work. Safe travels home.',
    'Thank you for today. Rest well, and travel safely.',
  ],
};

type AmmanClock = {
  date: string;
  hour: number;
  minute: number;
  second: number;
};

/** Odoo UTC strings have no timezone suffix. Treat them as UTC, then read Asia/Amman. */
export function ammanClock(utcValue: string | null | undefined): AmmanClock | null {
  if (!utcValue) return null;
  const normalized = utcValue.includes('T') ? utcValue : utcValue.replace(' ', 'T');
  const stamped = /(?:Z|[+-]\d{2}:?\d{2})$/.test(normalized) ? normalized : `${normalized}Z`;
  const instant = new Date(stamped);
  if (Number.isNaN(instant.getTime())) return null;

  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Amman',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(instant);
  const value = (type: string) => parts.find((part) => part.type === type)?.value ?? '';
  return {
    date: `${value('year')}-${value('month')}-${value('day')}`,
    hour: Number(value('hour')),
    minute: Number(value('minute')),
    second: Number(value('second')),
  };
}

export function greetingCategory(hour: number, minute: number, second: number, undertimeExempt: boolean): CheckInGreetingCategory {
  const totalSeconds = hour * 3600 + minute * 60 + second;
  if (totalSeconds < 8 * 3600) return 'early';
  // 08:15 is inclusive, so the on-time window lasts through 08:15:59.
  if (totalSeconds < 8 * 3600 + 16 * 60) return 'ontime';
  return undertimeExempt ? 'ontime' : 'late';
}

function stableIndex(seed: string, length: number): number {
  let hash = 2166136261;
  for (let i = 0; i < seed.length; i += 1) {
    hash ^= seed.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return Math.abs(hash >>> 0) % length;
}

export function buildAttendanceGreeting(input: {
  action: string;
  fixedSchedule: boolean;
  undertimeExempt: boolean;
  employeeId: number;
  checkInUtc: string | null | undefined;
  checkOutUtc?: string | null;
  lang: GreetingLang;
}): AttendanceGreeting | null {
  if (!input.fixedSchedule || !input.employeeId) return null;

  if (input.action === 'check_out') {
    const clock = ammanClock(input.checkOutUtc);
    if (!clock) return null;
    const messages = CHECKOUT_MESSAGES[input.lang];
    const index = stableIndex(`${input.employeeId}|${clock.date}|checkout|${input.lang}`, messages.length);
    return { category: 'checkout', message: messages[index], date: clock.date };
  }

  if (input.action !== 'check_in') return null;
  const clock = ammanClock(input.checkInUtc);
  if (!clock) return null;
  const category = greetingCategory(clock.hour, clock.minute, clock.second, input.undertimeExempt);
  const messages = MESSAGES[input.lang][category];
  const index = stableIndex(`${input.employeeId}|${clock.date}|${category}|${input.lang}`, messages.length);
  return { category, message: messages[index], date: clock.date };
}
