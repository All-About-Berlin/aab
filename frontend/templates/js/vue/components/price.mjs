import { getCurrencyTooltipText } from '/js/utils/exchangeRates.mjs';
import { formatCurrency } from '/js/utils/currency.mjs';

export default {
	props: {
		from: Number,
		to: Number,
		cents: Boolean,
		amount: Number,
		perMonth: Boolean,
		perYear: Boolean,
		relative: {
			type: Boolean,
			default: false,
		},
		locale: String,
	},
	data(){
		return {
			fromTooltipText: '',
			toTooltipText: '',
		}
	},
	created(){
		this.updateTooltipTexts();
	},
	computed: {
		showFrom(){
			return this.from != null && !this.to;
		},
		showRange(){
			return this.to != null && this.formattedAmount(this.from ?? this.amount) !== this.formattedAmount(this.to)
		},
		relativeDirection(){
			if(!this.relative) return null;
			const formatted = this.formattedAmount(this.from ?? this.amount);
			if(formatted.startsWith('-')) return 'down';
			if(parseFloat(formatted) === 0) return 'unchanged';
			return 'up';
		},
		iconAttrs(){
			return {
				up: { class: 'icon up', 'aria-label': 'increase' },
				down: { class: 'icon down', 'aria-label': 'decrease' },
				unchanged: { class: 'icon flatline', 'aria-hidden': 'true' },
			}[this.relativeDirection];
		},
	},
	methods: {
		formattedAmount(amount) {
			return formatCurrency(amount, this.cents, false, false, this.locale);
		},
		sign(amount) {
			const formatted = this.formattedAmount(amount);
			if(formatted.startsWith('-')) return '\u2212';
			if(this.relative && parseFloat(formatted) > 0) return '+';
			return '';
		},
		displayNumber(amount) {
			const formatted = this.formattedAmount(amount);
			return formatted.startsWith('-') ? formatted.slice(1) : formatted;
		},
		async updateTooltipTexts(){
			this.fromTooltipText = await getCurrencyTooltipText(this.from ?? this.amount ?? '');
			this.toTooltipText = await getCurrencyTooltipText(this.to ?? '');
		}
	},
	watch: {
		amount(){
			this.updateTooltipTexts();
		},
		from(){
			this.updateTooltipTexts();
		},
		to(){
			this.updateTooltipTexts();
		},
	},
	template: `
		<span class="price" :class="relativeDirection">
			<small v-if="showFrom">From&nbsp;</small>
			<span>{{ sign(from ?? amount) }}€<span class="currency" :data-currencies="fromTooltipText">{{ displayNumber(from ?? amount) }}</span><template v-if="showRange">&ndash;{{ sign(to) }}€<span class="currency" :data-currencies="toTooltipText">{{ displayNumber(to) }}</span></template></span>
			<small v-if="perMonth">&nbsp;/&nbsp;month</small>
			<small v-if="perYear">&nbsp;/&nbsp;year</small>
			<span v-if="iconAttrs" v-bind="iconAttrs"></span>
		</span>
	`,
}