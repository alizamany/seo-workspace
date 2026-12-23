<?php
/**
 * Plugin Name: SEO Workspace Helper
 * Description: به SEO Workspace اجازه می‌دهد با حساب وردپرس خودتان متن دسته‌ها را با تیتر و جدول، و Title و Meta Description را در Yoast یا Rank Math بنویسد. بدون ورود با همان حساب چیزی را عوض نمی‌کند و به جایی داده نمی‌فرستد.
 * Version: 1.0.0
 * Requires at least: 5.6
 * Requires PHP: 7.2
 * License: GPL-2.0-or-later
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

final class SEO_Workspace_Helper {
	const VERSION = '1.0.0';
	const TYPES   = array( 'page', 'post', 'product', 'product_cat', 'category' );
	const TERMS   = array( 'product_cat', 'category' );
	const MORE    = '<!--more-->';

	public static function start() {
		add_action( 'init', array( __CLASS__, 'keep_html' ), 20 );
		add_action( 'rest_api_init', array( __CLASS__, 'rest' ) );
		add_filter( 'woocommerce_taxonomy_archive_description_raw', array( __CLASS__, 'above' ), 5 );
		add_action( 'woocommerce_after_shop_loop', array( __CLASS__, 'below' ), 30 );
	}

	/** وردپرس تیتر، پاراگراف و جدول را از متن دسته حذف می‌کند؛ از این پس مثل متن نوشته‌ها فقط کد ناامن حذف می‌شود. */
	public static function keep_html() {
		remove_filter( 'pre_term_description', 'wp_filter_kses' );
		remove_filter( 'term_description', 'wp_kses_data' );
		add_filter( 'pre_term_description', 'wp_filter_post_kses' );
		add_filter( 'term_description', 'wp_kses_post' );
	}

	public static function rest() {
		register_rest_route( 'seo-workspace/v1', '/status', array(
			'methods'             => 'GET',
			'callback'            => array( __CLASS__, 'status' ),
			'permission_callback' => function () {
				return current_user_can( 'edit_pages' );
			},
		) );
		register_rest_field( self::TYPES, 'seo_workspace', array(
			'get_callback'    => array( __CLASS__, 'read' ),
			'update_callback' => array( __CLASS__, 'write' ),
			'schema'          => array(
				'type'       => 'object',
				'context'    => array( 'edit' ),
				'properties' => array(
					'title'       => array( 'type' => 'string' ),
					'description' => array( 'type' => 'string' ),
					'keyword'     => array( 'type' => 'string' ),
				),
			),
		) );
	}

	public static function status() {
		return array(
			'version'    => self::VERSION,
			'seo'        => self::plugin(),
			'hidden'     => '0' === (string) get_option( 'blog_public' ),
			'permalinks' => (string) get_option( 'permalink_structure' ),
		);
	}

	private static function plugin() {
		if ( class_exists( 'WPSEO_Taxonomy_Meta' ) ) {
			return 'yoast';
		}
		return defined( 'RANK_MATH_VERSION' ) ? 'rankmath' : '';
	}

	private static function keys() {
		return 'yoast' === self::plugin()
			? array( 'title' => '_yoast_wpseo_title', 'description' => '_yoast_wpseo_metadesc', 'keyword' => '_yoast_wpseo_focuskw' )
			: array( 'title' => 'rank_math_title', 'description' => 'rank_math_description', 'keyword' => 'rank_math_focus_keyword' );
	}

	/** شناسه و نوع چیزی که REST می‌خواند یا می‌نویسد: نوشته، دسته یا محصول ووکامرس. */
	private static function target( $item, $type = '' ) {
		if ( $item instanceof WP_Term ) {
			return array( 'term', $item->term_id, $item->taxonomy );
		}
		if ( $item instanceof WP_Post ) {
			return array( 'post', $item->ID, '' );
		}
		if ( is_object( $item ) && method_exists( $item, 'get_id' ) ) {
			return array( 'post', $item->get_id(), '' );
		}
		$id = isset( $item['id'] ) ? (int) $item['id'] : 0;
		return in_array( $type, self::TERMS, true ) ? array( 'term', $id, $type ) : array( 'post', $id, '' );
	}

	/** $type از خود REST می‌آید، چون با _fields کلید taxonomy در پاسخ نیست و دسته با نوشته اشتباه می‌شود. */
	public static function read( $item, $name = '', $request = null, $type = '' ) {
		list( $kind, $id, $taxonomy ) = self::target( $item, $type );
		$out = array( 'title' => '', 'description' => '', 'keyword' => '' );
		if ( ! self::plugin() ) {
			return $out;
		}
		if ( 'term' === $kind && 'yoast' === self::plugin() ) {
			$out['title']       = (string) WPSEO_Taxonomy_Meta::get_term_meta( $id, $taxonomy, 'title' );
			$out['description'] = (string) WPSEO_Taxonomy_Meta::get_term_meta( $id, $taxonomy, 'desc' );
			$out['keyword']     = (string) WPSEO_Taxonomy_Meta::get_term_meta( $id, $taxonomy, 'focuskw' );
			return $out;
		}
		foreach ( self::keys() as $name => $key ) {
			$out[ $name ] = (string) get_metadata( $kind, $id, $key, true );
		}
		return $out;
	}

	/** خود REST پیش از این بررسی کرده که کاربر اجازهٔ ویرایش همین مورد را دارد. هر کلیدی که نیاید دست نمی‌خورد. */
	public static function write( $value, $item ) {
		if ( ! self::plugin() || ! is_array( $value ) ) {
			return true;
		}
		$given = array();
		foreach ( array( 'title', 'description', 'keyword' ) as $name ) {
			if ( isset( $value[ $name ] ) && is_string( $value[ $name ] ) ) {
				$given[ $name ] = sanitize_text_field( $value[ $name ] );
			}
		}
		list( $kind, $id, $taxonomy ) = self::target( $item );
		if ( ! $given || ! $id ) {
			return true;
		}
		if ( 'term' === $kind && 'yoast' === self::plugin() ) {
			$names = array( 'title' => 'wpseo_title', 'description' => 'wpseo_desc', 'keyword' => 'wpseo_focuskw' );
			$meta  = array();
			foreach ( $given as $name => $text ) {
				$meta[ $names[ $name ] ] = $text;
			}
			WPSEO_Taxonomy_Meta::set_values( $id, $taxonomy, $meta );
			wp_update_term( $id, $taxonomy ); // Yoast نمایهٔ خودش را با این رویداد تازه می‌کند
			return true;
		}
		foreach ( self::keys() as $name => $key ) {
			if ( isset( $given[ $name ] ) ) {
				update_metadata( $kind, $id, $key, wp_slash( $given[ $name ] ) );
			}
		}
		return true;
	}

	/** متن دسته تا <!--more--> بالای محصول‌ها می‌ماند تا فهرست پایین نرود. */
	public static function above( $text ) {
		return is_string( $text ) && false !== strpos( $text, self::MORE ) ? strstr( $text, self::MORE, true ) : $text;
	}

	/** و بقیه‌اش پایین فهرست محصول‌ها، فقط در صفحهٔ اول دسته. */
	public static function below() {
		if ( ! is_tax( 'product_cat' ) || is_paged() ) {
			return;
		}
		$term = get_queried_object();
		$text = $term instanceof WP_Term ? $term->description : '';
		if ( false === strpos( $text, self::MORE ) ) {
			return;
		}
		$rest = substr( strstr( $text, self::MORE ), strlen( self::MORE ) );
		echo '<div class="term-description seo-workspace-more">' . wc_format_content( wp_kses_post( $rest ) ) . '</div>'; // phpcs:ignore WordPress.Security.EscapeOutput
	}
}

SEO_Workspace_Helper::start();
