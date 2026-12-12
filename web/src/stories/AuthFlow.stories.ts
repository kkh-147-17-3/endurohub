import type { Meta, StoryObj } from '@storybook/sveltekit';
import AuthFlowPreview from './AuthFlowPreview.svelte';

const meta = {
	id: 'public-auth-flow',
	title: '공개 화면/로그인과 회원가입',
	component: AuthFlowPreview,
	parameters: { layout: 'fullscreen' }
} satisfies Meta<typeof AuthFlowPreview>;

export default meta;
type Story = StoryObj<typeof meta>;

const enterCode: NonNullable<Story['play']> = async ({ canvas, userEvent }) => {
	await userEvent.click(canvas.getByRole('checkbox', { name: /서비스 이용약관/ }));
	await userEvent.click(canvas.getByRole('checkbox', { name: /개인정보 수집/ }));
	await userEvent.click(canvas.getByRole('button', { name: '이미 받은 코드 입력' }));
};

export const SocialLogin: Story = {
	name: '소셜 로그인',
	args: { view: 'login' }
};

export const LoginError: Story = {
	name: '소셜 계정 연결 오류',
	args: { view: 'login-error' }
};

export const CallbackRecovery: Story = {
	name: '로그인 취소와 다시 시도',
	args: { view: 'callback' }
};

export const EmailVerification: Story = {
	name: '이메일 입력과 가입 동의',
	args: { view: 'email' }
};

export const VerificationCode: Story = {
	name: '인증 코드 입력',
	args: { view: 'email' },
	play: enterCode
};

export const VerificationCodeError: Story = {
	name: '인증 코드 오류',
	args: { view: 'code-error' },
	play: async (context) => {
		await enterCode(context);
		await context.userEvent.type(context.canvas.getByRole('textbox', { name: '인증 코드' }), '222222');
	}
};

export const Nickname: Story = {
	name: '닉네임 설정',
	args: { view: 'nickname' }
};

export const NicknameError: Story = {
	name: '닉네임 중복 오류',
	args: { view: 'nickname-error' }
};

export const Sports: Story = {
	name: '관심 종목',
	args: { view: 'sports' }
};

export const Regions: Story = {
	name: '관심 지역',
	args: { view: 'regions' }
};

export const Records: Story = {
	name: '완주 기록 추가 또는 건너뛰기',
	args: { view: 'records' }
};

export const Complete: Story = {
	name: '가입 완료',
	args: { view: 'complete' }
};
