export const emailOptions = [
	{
		field: 'emailRegistrationOpen',
		name: 'email_registration_open',
		title: '접수 시작',
		description: '관심 대회 접수 전날 오전 9시에 알려드립니다. 전날 보내지 못하면 접수 당일에 알려드립니다.'
	},
	{
		field: 'emailRegistrationClosing',
		name: 'email_registration_closing',
		title: '접수 마감',
		description: '관심 대회 접수 마감 3일 전 오전 9시에 알려드립니다.'
	},
	{
		field: 'emailRaceChanges',
		name: 'email_race_changes',
		title: '대회 정보 변경',
		description: '관심 대회나 참가 예정 대회의 주요 변경 사항이 확정되면 알려드립니다.'
	},
	{
		field: 'emailRaceEve',
		name: 'email_race_eve',
		title: '대회 전날 안내',
		description: '참가 예정 대회의 준비 정보를 전날 오후 6시에 보내드립니다.'
	},
	{
		field: 'emailRecordReminder',
		name: 'email_record_reminder',
		title: '완주 기록 입력',
		description: '참가 예정 대회가 끝난 다음 날 오전 9시까지 기록이 없으면 알려드립니다.'
	},
	{
		field: 'emailSeasonRecap',
		name: 'email_season_recap',
		title: '연말 결산',
		description: '한 해 동안 남긴 완주 기록을 12월 31일 오후 6시에 정리해 보내드립니다.'
	}
] as const;
